from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DocumentTypeDetectionResult:
    document_type: str
    confidence: float
    reason: str


class DocumentTypeDetectionService:
    def detect_document_type(
        self,
        *,
        title: str,
        file_name: str,
        extracted_text: str | None = None,
        keywords: list[str] | None = None,
    ) -> DocumentTypeDetectionResult:
        haystack = self._normalized_text(
            " ".join(
                [
                    title,
                    file_name,
                    extracted_text or "",
                    " ".join(keywords or []),
                ]
            )
        )

        rules: tuple[tuple[str, tuple[str, ...], float, str], ...] = (
            (
                "income_certificate",
                (
                    "income certificate",
                    "income cert",
                    "income proof",
                    "revenue department",
                    "annual income",
                ),
                0.92,
                "income certificate terms were found",
            ),
            (
                "resume",
                (
                    "resume",
                    "curriculum vitae",
                    "cv",
                    "work experience",
                    "education",
                    "skills",
                    "projects",
                    "certifications",
                ),
                0.9,
                "resume/cv terms were found",
            ),
            (
                "identity",
                (
                    "aadhaar",
                    "aadhar",
                    "uidai",
                    "pan card",
                    "passport",
                    "driving licence",
                    "driving license",
                    "voter id",
                    "proof of identity",
                    "identity proof",
                ),
                0.94,
                "identity document terms were found",
            ),
            (
                "medical",
                (
                    "medical report",
                    "health report",
                    "lab report",
                    "diagnosis",
                    "prescription",
                    "patient",
                    "hospital",
                    "doctor",
                ),
                0.88,
                "medical terms were found",
            ),
            (
                "legal",
                (
                    "agreement",
                    "contract",
                    "affidavit",
                    "legal notice",
                    "court",
                    "lease deed",
                    "terms and conditions",
                ),
                0.86,
                "legal terms were found",
            ),
            (
                "bill",
                (
                    "invoice",
                    "bill",
                    "receipt",
                    "amount due",
                    "payment due",
                    "tax invoice",
                    "gstin",
                ),
                0.84,
                "billing terms were found",
            ),
            (
                "education",
                (
                    "marksheet",
                    "mark sheet",
                    "transcript",
                    "degree",
                    "bonafide",
                    "student",
                    "hall ticket",
                ),
                0.82,
                "education terms were found",
            ),
            (
                "certificate",
                (
                    "certificate",
                    "certified",
                    "completion certificate",
                    "participation certificate",
                ),
                0.78,
                "certificate terms were found",
            ),
        )

        best_match: DocumentTypeDetectionResult | None = None

        for document_type, triggers, confidence, reason in rules:
            matched_trigger_count = sum(
                1 for trigger in triggers if self._contains_trigger(haystack, trigger)
            )

            if matched_trigger_count == 0:
                continue

            score = min(confidence + ((matched_trigger_count - 1) * 0.02), 0.99)

            if best_match is None or score > best_match.confidence:
                best_match = DocumentTypeDetectionResult(
                    document_type=document_type,
                    confidence=score,
                    reason=reason,
                )

        if best_match is not None:
            return best_match

        return DocumentTypeDetectionResult(
            document_type="other",
            confidence=0.0,
            reason="no strong document type terms were found",
        )

    def _normalized_text(self, value: str) -> str:
        return " ".join(value.casefold().split())

    def _contains_trigger(self, haystack: str, trigger: str) -> bool:
        if " " in trigger:
            return trigger in haystack

        return re.search(rf"\b{re.escape(trigger)}\b", haystack) is not None
