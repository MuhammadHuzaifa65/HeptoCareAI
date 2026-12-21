-- ==============================================================================
-- HepatoCare AI — Database Schema & Row-Level Security Migration
-- Version: 001_initial_schema.sql
-- ==============================================================================

-- 1. Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ==============================================================================
-- 2. Profiles Table
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    username TEXT UNIQUE,
    full_name TEXT,
    date_of_birth DATE,
    created_at TIMESTAMPTZ DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL,
    updated_at TIMESTAMPTZ DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL
);

-- Profiles Row Level Security (RLS)
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view their own profile"
    ON public.profiles FOR SELECT
    USING (auth.uid() = id);

CREATE POLICY "Users can insert their own profile"
    ON public.profiles FOR INSERT
    WITH CHECK (auth.uid() = id);

CREATE POLICY "Users can update their own profile"
    ON public.profiles FOR UPDATE
    USING (auth.uid() = id)
    WITH CHECK (auth.uid() = id);

-- Auto-update updated_at timestamp trigger
CREATE OR REPLACE FUNCTION public.handle_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_profiles_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_updated_at();

-- Auto-create profile entry on auth.users sign-up
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO public.profiles (id, email, full_name, username, date_of_birth)
    VALUES (
        NEW.id,
        NEW.email,
        COALESCE(NEW.raw_user_meta_data->>'full_name', 'Patient'),
        COALESCE(NEW.raw_user_meta_data->>'username', SPLIT_PART(NEW.email, '@', 1)),
        (NEW.raw_user_meta_data->>'dob')::DATE
    )
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- ==============================================================================
-- 3. Prediction Records Table
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.prediction_records (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    input_data JSONB NOT NULL,
    result JSONB NOT NULL,
    model_version TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL
);

-- Prediction Records RLS
ALTER TABLE public.prediction_records ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view their own prediction records"
    ON public.prediction_records FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert their own prediction records"
    ON public.prediction_records FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete their own prediction records"
    ON public.prediction_records FOR DELETE
    USING (auth.uid() = user_id);

CREATE INDEX IF NOT EXISTS idx_prediction_records_user_id ON public.prediction_records(user_id);
CREATE INDEX IF NOT EXISTS idx_prediction_records_created_at ON public.prediction_records(created_at DESC);

-- ==============================================================================
-- 4. Medical Files Table
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.medical_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    file_size BIGINT NOT NULL,
    file_type TEXT NOT NULL,
    storage_path TEXT,
    validation_status TEXT NOT NULL,
    validation_details JSONB,
    created_at TIMESTAMPTZ DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL
);

-- Medical Files RLS
ALTER TABLE public.medical_files ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view their own medical files"
    ON public.medical_files FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert their own medical files"
    ON public.medical_files FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users can delete their own medical files"
    ON public.medical_files FOR DELETE
    USING (auth.uid() = user_id);

CREATE INDEX IF NOT EXISTS idx_medical_files_user_id ON public.medical_files(user_id);

-- ==============================================================================
-- 5. Model Versions Table
-- ==============================================================================
CREATE TABLE IF NOT EXISTS public.model_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version TEXT NOT NULL UNIQUE,
    architecture TEXT NOT NULL,
    description TEXT,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL
);

-- Seed initial model version metadata
INSERT INTO public.model_versions (version, architecture, description, is_active)
VALUES (
    '1.0.0',
    'MLP + Random Forest Hybrid Architecture (10 features)',
    'Academic early liver cancer screening support model utilizing clinical indicators and lifestyle factors.',
    TRUE
)
ON CONFLICT (version) DO NOTHING;

-- ==============================================================================
-- 6. Storage Bucket Configuration (Private)
-- ==============================================================================
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'medical-files',
    'medical-files',
    FALSE,
    52428800, -- 50 MB
    ARRAY['image/jpeg', 'image/png', 'application/pdf', 'application/dicom']
)
ON CONFLICT (id) DO UPDATE SET
    public = FALSE,
    file_size_limit = 52428800;

-- Storage RLS: Users can only upload and read files in their own folder
CREATE POLICY "Users can upload their own medical files"
    ON storage.objects FOR INSERT
    WITH CHECK (
        bucket_id = 'medical-files' AND
        (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Users can view their own medical files"
    ON storage.objects FOR SELECT
    USING (
        bucket_id = 'medical-files' AND
        (storage.foldername(name))[1] = auth.uid()::text
    );

CREATE POLICY "Users can delete their own medical files"
    ON storage.objects FOR DELETE
    USING (
        bucket_id = 'medical-files' AND
        (storage.foldername(name))[1] = auth.uid()::text
    );
