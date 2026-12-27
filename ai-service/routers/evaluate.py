"""
quote helpers. grading itself lives in the backend (app/services/grading) and
reaches the models through POST /llm/complete.
"""
from typing import List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter()


class EvidenceQuote(BaseModel):
    """A quoted piece of evidence from source material."""
    quote: str = Field(..., description="Exact text from source")
    line_number: Optional[int] = None
    confidence: float = Field(default=1.0, ge=0, le=1)
    context: Optional[str] = None


class ExtractEvidenceRequest(BaseModel):
    """Extract evidence quotes from response."""
    response_text: str
    keywords: List[str]
    context_window: int = 50


class ExtractEvidenceResponse(BaseModel):
    """Extracted evidence quotes."""
    quotes_found: List[EvidenceQuote]
    coverage: float = Field(..., ge=0, le=1, description="% of keywords found")


class VerifyEvidenceRequest(BaseModel):
    """Verify evidence quotes exist in source."""
    quotes: List[str]
    source_text: str


class VerifyEvidenceResponse(BaseModel):
    """Verification results."""
    verified: int
    hallucinated: int
    average_confidence: float
    results: List[dict]
    recommendation: str
    legally_defensible: bool


@router.post("/extract-evidence", response_model=ExtractEvidenceResponse)
async def extract_evidence(request: ExtractEvidenceRequest):
    """
    Extract exact quotes from response for keywords.
    Used to back up scoring judgments with evidence.
    """
    quotes_found = []
    keywords_found = 0
    
    for keyword in request.keywords:
        keyword_lower = keyword.lower()
        text_lower = request.response_text.lower()
        
        if keyword_lower in text_lower:
            keywords_found += 1
            start_pos = text_lower.find(keyword_lower)
            
            # Extract quote with context
            context_start = max(0, start_pos - request.context_window)
            quote_start = start_pos
            quote_end = start_pos + len(keyword)
            context_end = min(len(request.response_text), quote_end + request.context_window)
            
            quote_text = request.response_text[quote_start:quote_end]
            context = request.response_text[context_start:context_end]
            
            quotes_found.append(EvidenceQuote(
                quote=quote_text,
                confidence=1.0,
                context=context
            ))
    
    coverage = keywords_found / max(len(request.keywords), 1)
    
    return ExtractEvidenceResponse(
        quotes_found=quotes_found,
        coverage=coverage
    )


@router.post("/verify-evidence", response_model=VerifyEvidenceResponse)
async def verify_evidence(request: VerifyEvidenceRequest):
    """
    Verify that evidence quotes actually exist in source material.
    Detects hallucinated evidence.
    """
    verified = 0
    hallucinated = 0
    results = []
    
    source_lower = request.source_text.lower()
    
    for quote in request.quotes:
        quote_lower = quote.lower().strip()
        
        if quote_lower in source_lower:
            verified += 1
            results.append({
                "quote": quote,
                "found": True,
                "confidence": 1.0
            })
        else:
            hallucinated += 1
            results.append({
                "quote": quote,
                "found": False,
                "confidence": 0.0
            })
    
    total = len(request.quotes)
    hallucination_rate = hallucinated / max(total, 1)
    avg_confidence = (verified / max(total, 1)) if total > 0 else 0.0
    
    recommendation = (
        "✅ All quotes verified" if hallucinated == 0
        else f"⚠️ {hallucinated} quote(s) not found in source"
    )
    
    legally_defensible = hallucinated == 0 and avg_confidence >= 0.95
    
    return VerifyEvidenceResponse(
        verified=verified,
        hallucinated=hallucinated,
        average_confidence=avg_confidence,
        results=results,
        recommendation=recommendation,
        legally_defensible=legally_defensible
    )
