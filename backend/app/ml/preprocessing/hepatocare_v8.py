"""CT feature extraction from the HepatoCare V8 training export."""

import nibabel as nib
import numpy as np
from nibabel.processing import resample_from_to
from scipy.ndimage import gaussian_filter
from scipy.stats import entropy, kurtosis, skew


def load_liver_mask(mask_path, shape, affine):
    """Align the supplied whole-liver mask to the canonical CT grid."""
    mask_image = nib.load(str(mask_path), mmap=False)
    if mask_image.ndim != 3:
        raise ValueError("The liver mask must be a 3D NIfTI volume.")
    aligned = resample_from_to(mask_image, (shape, affine), order=0)
    values = aligned.get_fdata(dtype=np.float32)
    if not np.isfinite(values).all():
        raise ValueError("The liver mask contains non-finite values.")
    mask = values > 0
    if not mask.any():
        raise ValueError("The liver mask is empty or does not overlap the CT volume.")
    return mask


def crop_liver(volume, mask, margin=8):
    bounds = tuple(
        slice(max(0, coords.min() - margin), min(size, coords.max() + margin + 1))
        for coords, size in zip(np.where(mask), volume.shape)
    )
    return volume[bounds], mask[bounds]


def prepare_liver_slices(volume, mask, num_slices=32):
    import tensorflow as tf

    volume, mask = crop_liver(volume, mask)
    areas = mask.sum(axis=(0, 1))
    valid_indices = np.where(areas >= max(1, areas.max() * 0.10))[0]
    if len(valid_indices) == 0:
        raise ValueError("No valid liver slices")

    positions = np.linspace(0, len(valid_indices) - 1, min(num_slices, len(valid_indices))).astype(int)
    windows = [(-150, 250), (-50, 200), (0, 150)]
    images = []
    for z in valid_indices[positions]:
        ct_slice = volume[:, :, z]
        liver_mask = mask[:, :, z]
        channels = []
        for low, high in windows:
            channel = np.clip(ct_slice, low, high)
            channel = ((channel - low) / (high - low)) * 255.0
            channels.append(np.where(liver_mask, channel, 0))
        rgb = np.stack(channels, axis=-1)
        images.append(tf.image.resize_with_pad(rgb, 224, 224).numpy())
    return np.asarray(images, dtype=np.float32)


def extract_liver_radiomics(volume, mask, spacing):
    volume, mask = crop_liver(volume, mask)
    volume = np.clip(volume, -150, 250)
    values = volume[mask]
    features = [np.mean(values), np.std(values), np.median(values), skew(values), kurtosis(values)]
    features.extend(np.percentile(values, [1, 5, 10, 25, 50, 75, 90, 95, 99]))
    features.append(np.percentile(values, 75) - np.percentile(values, 25))

    hist, _ = np.histogram(values, bins=32, range=(-150, 250))
    hist = hist / max(hist.sum(), 1)
    features.extend(hist)
    features.append(entropy(hist + 1e-10))

    for low, high in [(-150, 0), (0, 30), (30, 60), (60, 100), (100, 150), (150, 251)]:
        features.append(np.mean((values >= low) & (values < high)))

    for sigma_mm in [1, 2, 3]:
        sigma = [sigma_mm / s for s in spacing]
        numerator = gaussian_filter(volume * mask, sigma=sigma)
        denominator = gaussian_filter(mask.astype(np.float32), sigma=sigma)
        smooth = numerator / np.maximum(denominator, 1e-6)
        residual = (volume - smooth)[mask]
        features.extend([
            np.mean(np.abs(residual)),
            np.std(residual),
            np.percentile(np.abs(residual), 90),
        ])

    features.append(mask.sum() * np.prod(spacing) / 1000)
    features = np.asarray(features, dtype=np.float32)
    features[~np.isfinite(features)] = np.nan
    return features


def aggregate_deep_features(features):
    return np.concatenate([
        np.mean(features, axis=0),
        np.max(features, axis=0),
        np.std(features, axis=0),
    ]).astype(np.float32)


def extract_all_features(volume, mask, spacing, resnet, densenet, efficientnet):
    from tensorflow.keras.applications.densenet import preprocess_input as densenet_preprocess
    from tensorflow.keras.applications.resnet50 import preprocess_input as resnet_preprocess

    radiomics = extract_liver_radiomics(volume, mask, spacing)
    slices = prepare_liver_slices(volume, mask)
    resnet_features = resnet.predict(resnet_preprocess(slices.copy()), batch_size=8, verbose=0)
    densenet_features = densenet.predict(densenet_preprocess(slices.copy()), batch_size=8, verbose=0)
    efficientnet_features = efficientnet.predict(slices.copy(), batch_size=8, verbose=0)
    return {
        "radiomics": radiomics,
        "resnet": aggregate_deep_features(resnet_features),
        "densenet": aggregate_deep_features(densenet_features),
        "efficientnet": aggregate_deep_features(efficientnet_features),
    }
