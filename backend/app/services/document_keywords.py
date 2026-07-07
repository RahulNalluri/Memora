from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class DocumentKeywordConfig:
    max_frequency_terms: int = 12
    max_phrase_keywords: int = 20
    min_token_length: int = 2
    known_short_terms: set[str] = field(
        default_factory=lambda: {
            "cv",
            "dob",
            "id",
            "it",
            "pan",
            "po",
            "qr",
        }
    )
    ocr_noise_terms: set[str] = field(
        default_factory=lambda: {
            "ard",
            "cs0",
            "d0h",
            "erded",
            "hl",
            "mm",
            "olving",
            "se",
            "tsao",
            "uo",
            "veeco",
            "wor",
        }
    )
    generic_document_terms: set[str] = field(
        default_factory=lambda: {
            "address",
            "app",
            "authentication",
            "avail",
            "available",
            "birth",
            "citizenship",
            "code",
            "date",
            "details",
            "enrolment",
            "gov",
            "government",
            "holder",
            "india",
            "information",
            "number",
            "online",
            "proof",
            "services",
            "should",
            "using",
            "verified",
            "word",
        }
    )
    aliases: dict[str, list[str]] = field(
        default_factory=lambda: {
            "aadhaar": ["aadhar", "adhar", "uidai", "identity"],
            "aadhar": ["aadhaar", "adhar", "uidai", "identity"],
            "adhar": ["aadhaar", "aadhar", "uidai", "identity"],
            "uidai": ["aadhaar", "aadhar", "identity"],
            "pan": ["identity", "tax", "permanent account number"],
            "passport": ["identity", "travel document"],
            "resume": ["cv", "curriculum vitae"],
            "cv": ["resume", "curriculum vitae"],
            "bill": ["invoice", "receipt"],
            "invoice": ["bill", "receipt"],
            "receipt": ["bill", "invoice"],
            "certificate": ["proof", "document"],
            "income": ["salary", "earnings"],
            "medical": ["health", "report"],
            "marksheet": ["education", "academic", "certificate"],
            "degree": ["education", "academic", "certificate"],
            "license": ["licence", "identity"],
            "licence": ["license", "identity"],
        }
    )


@dataclass(frozen=True, slots=True)
class DocumentKeywordResult:
    keywords: list[str]
    phrase_keywords: list[str]
    extracted_identifiers: dict[str, list[str]]


class DocumentKeywordService:
    def __init__(
        self,
        config: DocumentKeywordConfig | None = None,
    ) -> None:
        self.config = config or DocumentKeywordConfig()

    def extract_keywords(
        self,
        *,
        title: str,
        file_name: str,
        document_type: str,
        owner_name: str | None = None,
        extracted_text: str | None = None,
        max_keywords: int = 50,
    ) -> DocumentKeywordResult:
        candidates: list[str] = []

        candidates.extend(self._tokens(title))
        candidates.extend(self._tokens(file_name))
        candidates.extend(self._tokens(document_type.replace("_", " ")))

        if owner_name:
            candidates.extend(self._tokens(owner_name))

        phrase_keywords = self._extract_phrase_keywords(
            title=title,
            file_name=file_name,
            document_type=document_type,
            extracted_text=extracted_text,
        )
        identifiers = self._extract_identifiers(extracted_text or "")

        for phrase in phrase_keywords:
            candidates.append(phrase)

        for identifier_values in identifiers.values():
            candidates.extend(identifier_values)

        if extracted_text:
            candidates.extend(self._important_terms(extracted_text))

        expanded = self._expand_aliases(candidates)
        normalized = self._dedupe(expanded)

        return DocumentKeywordResult(
            keywords=normalized[:max_keywords],
            phrase_keywords=phrase_keywords,
            extracted_identifiers=identifiers,
        )

    def _tokens(self, value: str) -> list[str]:
        normalized = self._normalize(value)
        return [
            token
            for token in re.findall(r"[a-z0-9]+", normalized)
            if self._is_useful_token(token)
        ]

    def _important_terms(self, value: str) -> list[str]:
        normalized = self._normalize(value)
        tokens = re.findall(r"[a-z0-9]+", normalized)

        frequency: dict[str, int] = {}

        for token in tokens:
            if not self._is_useful_token(token):
                continue

            if self._looks_like_noise(token):
                continue

            if token in self.config.generic_document_terms:
                continue

            frequency[token] = frequency.get(token, 0) + 1

        return [
            token
            for token, _count in sorted(
                frequency.items(),
                key=lambda item: (-item[1], item[0]),
            )[: self.config.max_frequency_terms]
        ]

    def _extract_phrase_keywords(
        self,
        *,
        title: str,
        file_name: str,
        document_type: str,
        extracted_text: str | None,
    ) -> list[str]:
        text = self._normalize(
            " ".join(
                part
                for part in [
                    title,
                    file_name,
                    document_type.replace("_", " "),
                    extracted_text or "",
                ]
                if part
            )
        )

        known_phrases = [
            "aadhaar card",
            "aadhar card",
            "pan card",
            "income certificate",
            "birth certificate",
            "medical report",
            "bank statement",
            "salary slip",
            "degree certificate",
            "marksheet",
            "resume",
            "curriculum vitae",
            "passport",
            "driving license",
            "driving licence",
            "electricity bill",
            "phone bill",
            "tax invoice",
            "insurance policy",
        ]

        phrase_keywords: list[str] = []

        for phrase in known_phrases:
            if phrase in text and phrase not in phrase_keywords:
                phrase_keywords.append(phrase)

            if len(phrase_keywords) >= self.config.max_phrase_keywords:
                break

        return phrase_keywords

    def _extract_identifiers(self, value: str) -> dict[str, list[str]]:
        normalized = self._normalize(value)
        identifiers: dict[str, list[str]] = {}

        pan_numbers = re.findall(r"\b[a-z]{5}[0-9]{4}[a-z]\b", normalized)
        aadhaar_like = self._extract_aadhaar_numbers(normalized)
        invoice_numbers = re.findall(
            r"\b(?:invoice\s*(?:no|number|#)?|inv(?:\s+|#|:|-))\s*[:\-]?\s*([a-z0-9][a-z0-9\-\/]{3,})\b",
            normalized,
        )
        roll_numbers = re.findall(
            r"\b(?:roll|hall ticket|registration)\s*(?:no|number)?\s*[:\-]?\s*([a-z0-9\-\/]{4,})\b",
            normalized,
        )

        if pan_numbers:
            identifiers["pan_numbers"] = self._dedupe(pan_numbers)

        if aadhaar_like:
            identifiers["aadhaar_numbers"] = self._dedupe(aadhaar_like)

        if invoice_numbers:
            identifiers["invoice_numbers"] = self._dedupe(invoice_numbers)

        if roll_numbers:
            identifiers["roll_numbers"] = self._dedupe(roll_numbers)

        return identifiers

    def _extract_aadhaar_numbers(self, normalized_text: str) -> list[str]:
        if not re.search(r"\b(aadhaar|aadhar|adhar|uidai)\b", normalized_text):
            return []

        aadhaar_numbers: list[str] = []

        for match in re.finditer(r"(?:\d[\s-]?){12}", normalized_text):
            start = max(0, match.start() - 80)
            end = min(len(normalized_text), match.end() + 80)
            context = normalized_text[start:end]

            if not re.search(r"\b(aadhaar|aadhar|adhar|uidai)\b", context):
                continue

            digits = "".join(re.findall(r"\d", match.group(0)))

            if not self._looks_like_phone_number_context(context):
                aadhaar_numbers.append(digits)

        return self._dedupe(aadhaar_numbers)

    def _looks_like_phone_number_context(self, context: str) -> bool:
        return bool(
            re.search(
                r"\b(phone|mobile|contact|tel|telephone|whatsapp)\b|\+91",
                context,
            )
        )

    def _expand_aliases(self, keywords: list[str]) -> list[str]:
        expanded: list[str] = []

        for keyword in keywords:
            normalized_keyword = self._normalize(keyword)

            if not normalized_keyword:
                continue

            expanded.append(normalized_keyword)
            expanded.extend(self.config.aliases.get(normalized_keyword, []))

        return expanded

    def _dedupe(self, values: list[str]) -> list[str]:
        normalized_values: list[str] = []

        for value in values:
            normalized = self._normalize(value)

            if normalized and normalized not in normalized_values:
                normalized_values.append(normalized)

        return normalized_values

    def _normalize(self, value: str) -> str:
        normalized = unicodedata.normalize("NFKC", value)
        return " ".join(normalized.casefold().split())

    def _is_useful_token(self, token: str) -> bool:
        if token in self.config.known_short_terms:
            return True

        return (
            len(token) >= max(self.config.min_token_length, 3)
            and token not in self._stopwords()
            and token not in self.config.ocr_noise_terms
            and not token.isdigit()
            and not self._looks_like_mixed_ocr_noise(token)
        )

    def _looks_like_noise(self, token: str) -> bool:
        if token in self.config.known_short_terms:
            return False

        if token in self.config.ocr_noise_terms:
            return True

        if len(set(token)) <= 1:
            return True

        if len(token) > 40:
            return True

        if self._looks_like_mixed_ocr_noise(token):
            return True

        return False

    def _looks_like_mixed_ocr_noise(self, token: str) -> bool:
        if token in self.config.known_short_terms:
            return False

        has_alpha = any(character.isalpha() for character in token)
        has_digit = any(character.isdigit() for character in token)

        if has_alpha and has_digit and len(token) <= 4:
            return True

        return False

    def _stopwords(self) -> set[str]:
        return {
            "a",
            "an",
            "and",
            "are",
            "as",
            "at",
            "be",
            "by",
            "document",
            "file",
            "for",
            "from",
            "has",
            "have",
            "he",
            "in",
            "is",
            "it",
            "me",
            "my",
            "no",
            "not",
            "of",
            "on",
            "or",
            "pdf",
            "please",
            "send",
            "show",
            "the",
            "this",
            "to",
            "with",
            "your",
        }
