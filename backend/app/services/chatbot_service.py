"""
Chatbot service: Local educational liver health Question & Answer engine.
Runs 100% locally with zero external API calls or third-party dependencies.
Provides structured, evidence-based educational guidance on liver cancer,
risk factors, liver function tests (LFTs), and medical imaging.
"""

import logging
import uuid
import re
from typing import Optional

logger = logging.getLogger(__name__)

# Structured local clinical knowledge base for liver health Q&A
KNOWLEDGE_TOPICS = [
    {
        "keywords": ["what is liver cancer", "hepatocellular", "hcc", "primary liver cancer", "tumor", "carcinoma"],
        "answer": (
            "**Liver Cancer (Hepatocellular Carcinoma / HCC):**\n\n"
            "• **Overview:** Primary liver cancer begins in the tissues of the liver. The most common type is Hepatocellular Carcinoma (HCC), accounting for approximately 75%–85% of primary liver cancers.\n"
            "• **Pathophysiology:** HCC typically develops in the context of chronic liver inflammation and cirrhosis. Healthy liver cells gradually become scarred (fibrosis), leading to cirrhosis and eventually malignant cellular transformation.\n"
            "• **Key Fact:** Early detection significantly increases treatment success through resection, liver transplantation, or targeted ablation."
        ),
    },
    {
        "keywords": ["risk factor", "causes", "why liver cancer", "who gets", "risk"],
        "answer": (
            "**Major Liver Cancer Risk Factors:**\n\n"
            "1. **Chronic Viral Hepatitis (B and C):** Leading global cause of cirrhosis and HCC.\n"
            "2. **Excessive Alcohol Consumption:** Heavy intake over years causes alcoholic cirrhosis.\n"
            "3. **Metabolic Dysfunction / Fatty Liver (MASLD/MASH):** Obesity and Type 2 Diabetes cause fat accumulation and chronic inflammation in liver cells.\n"
            "4. **Cirrhosis:** Regardless of cause, any long-standing cirrhosis sharply elevates HCC risk.\n"
            "5. **Genetic Factors:** Hereditary conditions like hemochromatosis (iron overload) or alpha-1 antitrypsin deficiency.\n"
            "6. **Aflatoxins:** Fungal toxins found in improperly stored grains/peanuts in certain regions."
        ),
    },
    {
        "keywords": ["liver function test", "lft", "alt", "ast", "blood test", "enzyme", "bilirubin", "albumin"],
        "answer": (
            "**Understanding Liver Function Tests (LFTs):**\n\n"
            "• **ALT (Alanine Aminotransferase):** Normal range is approximately 7–56 U/L. ALT is primarily found inside liver cells; elevated ALT in the bloodstream indicates ongoing liver cell injury or stress.\n"
            "• **AST (Aspartate Aminotransferase):** Found in liver and heart muscles. Normal is typically 10–40 U/L. The AST/ALT ratio is useful in identifying alcoholic vs. metabolic liver disease.\n"
            "• **Total Bilirubin:** Measures bile pigment clearance. Elevated levels (>1.2 mg/dL) cause jaundice.\n"
            "• **Albumin:** Synthesized exclusively by hepatocytes. Low albumin indicates compromised liver synthesis ability."
        ),
    },
    {
        "keywords": ["ct scan", "mri", "ultrasound", "scan", "imaging", "x-ray", "radiology", "biopsy"],
        "answer": (
            "**Role of Medical Imaging in Liver Health:**\n\n"
            "• **Abdominal Ultrasound:** Primary frontline screening modality for detecting focal liver lesions or fatty infiltration.\n"
            "• **Triple-Phase Contrast CT:** Scans the liver during arterial, portal venous, and delayed phases. HCC has a classic imaging hallmark: early arterial hyper-enhancement followed by rapid 'washout' in the venous phase.\n"
            "• **Dynamic Contrast-Enhanced MRI:** Offers superior soft-tissue resolution, especially useful for lesions under 2 cm or in cirrhotic livers.\n"
            "• **Notice:** In HepatoCare AI, uploaded imaging files are validated for structural integrity and metadata, but clinical diagnostic interpretation requires an experienced radiologist."
        ),
    },
    {
        "keywords": ["symptom", "warning sign", "early sign", "pain", "jaundice", "yellow"],
        "answer": (
            "**Symptoms & Clinical Signs of Liver Disease:**\n\n"
            "• **Early Stage:** Often completely asymptomatic. This is why regular routine screening for high-risk individuals is vital.\n"
            "• **Progressive Symptoms:**\n"
            "  - Unexplained weight loss and loss of appetite\n"
            "  - Persistent dull ache or pain in the upper right quadrant of the abdomen\n"
            "  - Jaundice (yellowing of the sclera of the eyes and skin)\n"
            "  - Dark tea-colored urine and pale stools\n"
            "  - Abdominal swelling due to fluid accumulation (ascites)\n"
            "  - Persistent chronic fatigue and weakness"
        ),
    },
    {
        "keywords": ["prevention", "prevent", "diet", "lifestyle", "food", "healthy liver", "exercise"],
        "answer": (
            "**Evidence-Based Liver Health & Prevention Tips:**\n\n"
            "• **Hepatitis B Vaccination:** Complete vaccination provides lifelong protection against HBV-induced cirrhosis and liver cancer.\n"
            "• **Limit or Eliminate Alcohol:** Avoid heavy drinking to protect hepatocytes from toxic ethanol metabolites.\n"
            "• **Maintain a Healthy BMI:** Regular physical activity (at least 150 mins/week) and a Mediterranean diet reduce fatty liver risks.\n"
            "• **Manage Metabolic Health:** Control blood sugar and blood pressure to reduce systemic insulin resistance.\n"
            "• **Avoid Unregulated Supplements:** Certain herbal remedies and megadoses of vitamins can cause drug-induced liver injury (DILI)."
        ),
    },
    {
        "keywords": ["emergency", "urgent", "blood", "severe pain", "hospital", "911"],
        "answer": (
            "⚠️ **URGENT MEDICAL GUIDANCE:**\n\n"
            "If you or someone you know is experiencing:\n"
            "• Sudden, severe abdominal pain\n"
            "• Vomiting blood or passing black, tarry stools (gastrointestinal hemorrhage)\n"
            "• High fever with severe chills and jaundice\n"
            "• Sudden confusion, lethargy, or extreme disorientation (hepatic encephalopathy)\n\n"
            "**Please call emergency medical services immediately (911 or your local emergency number) or go to the nearest emergency department.**"
        ),
    },
    {
        "keywords": ["hepatocare", "how does this app work", "screening model", "what-if", "simulator"],
        "answer": (
            "**About HepatoCare AI:**\n\n"
            "• **Screening Engine:** HepatoCare AI uses a hybrid Multi-Layer Perceptron (neural network) and Random Forest ensemble to assess early liver cancer risk using 10 clinical and lifestyle features.\n"
            "• **What-If Simulator:** Allows you to adjust variables (like reducing BMI or alcohol) to explore model sensitivity.\n"
            "• **5-Layer Medical File Verification:** Validates the format, magic bytes, integrity, and medical content of your lab PDFs, clinical images, and DICOM files.\n"
            "• **Important Reminder:** This is an academic screening tool, not a clinical diagnosis. Always discuss results with a certified healthcare professional."
        ),
    },
]


def _match_topic(query: str) -> Optional[str]:
    """Search for the best-matching educational response based on query keywords."""
    clean_q = re.sub(r"[^\w\s]", "", query.lower())

    # Score each topic by matched keyword count
    best_answer = None
    best_score = 0

    for topic in KNOWLEDGE_TOPICS:
        score = 0
        for kw in topic["keywords"]:
            if kw in clean_q:
                score += len(kw.split()) * 2
            else:
                words = kw.split()
                if all(w in clean_q for w in words):
                    score += len(words)
        if score > best_score:
            best_score = score
            best_answer = topic["answer"]

    return best_answer if best_score > 0 else None


def get_chat_response(message: str, session_id: Optional[str] = None) -> dict:
    """
    Generate an instant educational liver health response locally.
    Zero external APIs required.
    """
    sid = session_id or str(uuid.uuid4())
    cleaned = message.strip()

    if not cleaned:
        return {
            "reply": "Please ask a question regarding liver health, risk factors, or medical tests.",
            "session_id": sid,
            "service_available": True,
        }

    matched_answer = _match_topic(cleaned)

    if matched_answer:
        reply = matched_answer
    else:
        reply = (
            f"**Regarding your question on \"{cleaned}\":**\n\n"
            "Liver health is closely tied to metabolic factors, viral exposure, and lifestyle choices. "
            "For general liver health maintenance:\n\n"
            "• Monitor your liver enzymes (ALT, AST) through routine laboratory tests.\n"
            "• Maintain a healthy BMI (18.5–24.9 kg/m²) through regular physical exercise.\n"
            "• Moderate or abstain from alcohol consumption to prevent cellular fibrosis.\n"
            "• Ensure you are vaccinated against viral Hepatitis A and B.\n\n"
            "💡 *Tip:* You can ask me specific questions like: *\"What is ALT?\"*, *\"What are common liver cancer risk factors?\"*, *\"What is a triple-phase CT scan?\"*, or *\"What are early signs of liver disease?\"*."
        )

    return {
        "reply": reply,
        "session_id": sid,
        "service_available": True,
    }
