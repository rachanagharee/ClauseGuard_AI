"""Initial, transparent rules for screening contract clauses for potential risks.

These rules are screening indicators, not legal conclusions. They intentionally
look for specific wording or missing provisions rather than flagging keywords
by themselves.
"""

import re
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import select

from database.db import SessionLocal
from database.models import Clause, Contract, RiskFinding


@dataclass(frozen=True)
class _FindingDraft:
    """Values for a risk finding before it is saved to the database."""

    risk_category: str
    severity: str
    risk_title: str
    risk_description: str
    reason: str
    suggested_action: str
    confidence: float
    evidence: Optional[str]
    clause_id: Optional[int]


@dataclass(frozen=True)
class _ClauseRule:
    """One specific clause-text pattern and the finding it should create."""

    pattern: re.Pattern
    risk_category: str
    severity: str
    risk_title: str
    risk_description: str
    reason: str
    suggested_action: str
    confidence: float


@dataclass(frozen=True)
class _MissingProvisionRule:
    """A contextual provision check that can create a contract-level note."""

    risk_category: str
    severity: str
    risk_title: str
    risk_description: str
    reason: str
    suggested_action: str
    confidence: float
    provision_pattern: re.Pattern
    context_pattern: re.Pattern


# The expressions below require a specific risk condition, not just a topic word.
_CLAUSE_RULES = (
    _ClauseRule(
        pattern=re.compile(
            r"\b(?:unlimited|uncapped)\b[^.!?\n]{0,100}\b"
            r"(?:liability|liable)\b|"
            r"\b(?:liability|liable)\b[^.!?\n]{0,100}\b"
            r"(?:unlimited|uncapped|without\s+(?:any\s+)?(?:limit|cap)|"
            r"no\s+(?:aggregate\s+)?(?:limit|cap))\b|"
            r"\bno\s+cap\s+on\s+(?:either\s+)?party'?s?\s+liability\b",
            re.IGNORECASE,
        ),
        risk_category="Liability",
        severity="High",
        risk_title="Potentially uncapped liability",
        risk_description=(
            "The clause appears to state that liability is unlimited or has "
            "no cap."
        ),
        reason=(
            "The clause expressly connects liability with unlimited, uncapped, "
            "or no-limit language."
        ),
        suggested_action=(
            "Review whether the parties intend a liability cap and whether "
            "any exceptions should be defined."
        ),
        confidence=0.9,
    ),
    _ClauseRule(
        pattern=re.compile(
            r"\bonly\s+(?:(?:the\s+)?(?:customer|client|buyer|seller|provider|"
            r"supplier|vendor|contractor|licensor|licensee|first party|"
            r"second party|party a|party b)|"
            r"[A-Z][A-Za-z0-9&'-]*(?:\s+[A-Z][A-Za-z0-9&'-]*){0,3})"
            r"\s+(?:may|shall|can)\s+terminate\b|"
            r"\b(?:customer|client|buyer|seller|provider|supplier|vendor|"
            r"contractor|licensor|licensee|first party|second party|party a|"
            r"party b)\s+(?:may|shall|can)\s+terminate\b[^.!?\n]*\bbut\b"
            r"[^.!?\n]*\b(?:other party|(?:customer|client|buyer|seller|"
            r"provider|supplier|vendor|contractor|licensor|licensee))\s+"
            r"(?:may not|cannot|can not|shall not)\s+terminate\b",
            re.IGNORECASE,
        ),
        risk_category="Termination",
        severity="High",
        risk_title="Potentially one-sided termination right",
        risk_description=(
            "The clause appears to grant a termination right to only one "
            "party, or explicitly deny that right to the other party."
        ),
        reason=(
            "The clause expressly limits the termination right to one party."
        ),
        suggested_action=(
            "Confirm that the termination rights and any notice periods are "
            "intended to be one-sided."
        ),
        confidence=0.86,
    ),
    _ClauseRule(
        pattern=re.compile(
            r"\bonly\s+(?:(?:the\s+)?(?:customer|client|buyer|seller|provider|"
            r"supplier|vendor|contractor|licensor|licensee|first party|"
            r"second party|party a|party b)|"
            r"[A-Z][A-Za-z0-9&'-]*(?:\s+[A-Z][A-Za-z0-9&'-]*){0,3})"
            r"\s+(?:shall|will|must)\s+indemnif(?:y|ies)\b|"
            r"\b(?:customer|client|buyer|seller|provider|supplier|vendor|"
            r"contractor|licensor|licensee|first party|second party|party a|"
            r"party b)\s+(?:shall|will|must)\s+indemnif(?:y|ies)\b"
            r"[^.!?\n]*\bbut\b[^.!?\n]*\b(?:other party|(?:customer|client|"
            r"buyer|seller|provider|supplier|vendor|contractor|licensor|"
            r"licensee))\s+(?:shall not|will not|must not)\s+indemnif(?:y|ies)\b",
            re.IGNORECASE,
        ),
        risk_category="Indemnification",
        severity="High",
        risk_title="Potentially one-sided indemnification",
        risk_description=(
            "The clause appears to expressly make indemnification one-sided."
        ),
        reason=(
            "The clause identifies only one party as having an indemnification "
            "obligation, or explicitly says the other party has none."
        ),
        suggested_action=(
            "Review which parties should indemnify and the scope of each "
            "indemnification obligation."
        ),
        confidence=0.82,
    ),
)

_PAYMENT_OBLIGATION = re.compile(
    r"\b(?:shall|must|will)\s+pay\b|"
    r"\b(?:payment|invoice|fees?|amounts?)\s+(?:is|are)\s+(?:due|payable)\b|"
    r"\bpayment\s+(?:shall|must|will)\s+be\s+made\b",
    re.IGNORECASE,
)
_PAYMENT_DEADLINE = re.compile(
    r"\bwithin\s+\d+\s+(?:business\s+)?days?\b|"
    r"\b\d+\s+(?:business\s+)?days?\s+(?:after|from|of)\b|"
    r"\bnet\s+\d+\b|\bno later than\b|\bon or before\b|"
    r"\b(?:upon|on)\s+receipt\b|"
    r"\bby\s+(?:the\s+)?(?:\d{1,2}(?:st|nd|rd|th)?\s+)?"
    r"(?:January|February|March|April|May|June|July|August|September|"
    r"October|November|December)\b|\bby\s+\d{4}-\d{2}-\d{2}\b|"
    r"\bon\s+(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?\b",
    re.IGNORECASE,
)
_PAYMENT_REFERENCE = re.compile(
    r"\b(?:pay(?:ment)?s?|invoices?|fees?|amounts?|balance|charges?|"
    r"compensation)\b",
    re.IGNORECASE,
)

_CONFIDENTIALITY_OBLIGATION = re.compile(
    r"\b(?:shall|must|will)\s+(?:keep|hold|maintain|protect|safeguard)\s+"
    r"[^.!?\n]{0,100}\bconfidential\b|"
    r"\b(?:shall|must|will)\s+not\s+(?:disclose|publish|share)\b"
    r"[^.!?\n]{0,100}\b(?:confidential|information|data)\b|"
    r"\b(?:agrees?|agree)\s+to\s+(?:keep|protect|not disclose)\b"
    r"[^.!?\n]{0,100}\b(?:confidential|information|data)\b",
    re.IGNORECASE,
)
_GOVERNING_LAW_PROVISION = re.compile(
    r"\bgoverned\s+by\s+(?:the\s+)?laws?\s+of\s+"
    r"[A-Za-z][A-Za-z .,'-]*|"
    r"\bgoverning\s+law\s+(?:is|shall\s+be)\s+"
    r"[A-Za-z][A-Za-z .,'-]*",
    re.IGNORECASE,
)
_DISPUTE_RESOLUTION_PROVISION = re.compile(
    r"\bdisputes?\s+(?:shall|will|must)\s+be\s+"
    r"(?:resolved|settled|submitted|determined)\b|"
    r"\b(?:shall|will|must)\s+(?:resolve|settle|submit)\s+"
    r"(?:any\s+)?disputes?\b|"
    r"\b(?:binding\s+)?arbitration\s+(?:shall|will|must)\b|"
    r"\b(?:exclusive\s+)?jurisdiction\s+of\s+the\s+courts?\s+of\b|"
    r"\bsubmit(?:s|ted)?\s+to\s+the\s+exclusive\s+jurisdiction\b",
    re.IGNORECASE,
)
_DURATION_PROVISION = re.compile(
    r"\bterm\s+of\s+(?:this\s+)?(?:agreement|contract)\s+"
    r"(?:is|shall be|will be)\s+"
    r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|a year|"
    r"an? initial|perpetual|until|from)\b|"
    r"\b(?:expires?|expiration|renewal|automatically\s+renew(?:s|ed)?)"
    r"\b[^.!?\n]{0,60}\b(?:on|for|by|for an additional)\b|"
    r"\bfor\s+a\s+period\s+of\s+\d+\b|"
    r"\b(?:continues?|will continue|shall continue|remains? in effect|"
    r"remains? in force)\s+for\s+\d+\s+(?:days?|weeks?|months?|years?)\b|"
    r"\bcontinues?\s+until\b|\beffective\s+until\b|\buntil\s+terminated\b",
    re.IGNORECASE,
)
_INTELLECTUAL_PROPERTY = re.compile(
    r"\bintellectual property\b|\bwork product\b|\b(?:copyright|patent|"
    r"trademark|source code|deliverables?)\b",
    re.IGNORECASE,
)
_IP_OWNERSHIP = re.compile(
    r"\bownership of\b[^.!?\n]{0,100}\b(?:vests|belongs|remains|"
    r"shall be owned|will be owned|is owned|transfers|assigned|retained)\b|"
    r"\b(?:intellectual property|work product|copyright|patent|trademark|"
    r"source code|deliverables?)\b[^.!?\n]{0,100}\b"
    r"(?:owned by|vests in|belongs to|"
    r"assigned to|transfers to|shall be owned by|will be owned by)\b|"
    r"\b(?:retains?|owns?)\b[^.!?\n]{0,100}\b(?:all\s+)?"
    r"(?:pre-existing\s+)?(?:intellectual property|work product|copyright|"
    r"patent|trademark|source code|deliverables?)\b|"
    r"\b(?:retains?|owns?)\s+ownership of\b[^.!?\n]{0,100}\b"
    r"(?:intellectual property|work product|copyright|patent|trademark|"
    r"source code)\b",
    re.IGNORECASE,
)
_UNCLEAR_IP_OWNERSHIP = re.compile(
    r"\b(?:ownership|owner)\b[^.!?\n]{0,100}\b"
    r"(?:to be determined|will be determined|to be agreed|will be agreed|"
    r"unclear|unspecified|"
    r"subject to future agreement)\b",
    re.IGNORECASE,
)

_MISSING_PROVISION_RULES = (
    _MissingProvisionRule(
        risk_category="Confidentiality",
        severity="Medium",
        risk_title="Confidentiality provision not detected; review if relevant",
        risk_description=(
            "A confidentiality-related reference was found, but a clear "
            "confidentiality obligation was not detected in the contract text. "
            "This screening note does not determine whether such a provision "
            "is required or whether the contract is deficient."
        ),
        reason=(
            "The text refers to confidentiality or sensitive information, "
            "but no matching obligation was detected."
        ),
        suggested_action=(
            "Review whether a confidentiality provision is relevant to this "
            "agreement and, if so, whether its scope, exceptions, and duration "
            "are clear."
        ),
        confidence=0.58,
        provision_pattern=_CONFIDENTIALITY_OBLIGATION,
        context_pattern=re.compile(
            r"\bconfidential(?:ity)?\b|\bsensitive information\b",
            re.IGNORECASE,
        ),
    ),
    _MissingProvisionRule(
        risk_category="Governing Law",
        severity="Medium",
        risk_title="Governing-law provision not detected; review if relevant",
        risk_description=(
            "A governing-law-related reference was found, but a clear "
            "selection was not detected in the contract text. This screening "
            "note does not determine whether a provision is required or "
            "whether the contract is deficient."
        ),
        reason=(
            "The text refers to applicable law or jurisdiction, but no clear "
            "governing-law selection was detected."
        ),
        suggested_action=(
            "Review whether a governing-law provision is relevant and whether "
            "the intended jurisdiction is stated clearly."
        ),
        confidence=0.58,
        provision_pattern=_GOVERNING_LAW_PROVISION,
        context_pattern=re.compile(
            r"\bgoverning law\b|\bapplicable law\b|\bchoice of law\b|"
            r"\bjurisdiction\b",
            re.IGNORECASE,
        ),
    ),
    _MissingProvisionRule(
        risk_category="Dispute Resolution",
        severity="Medium",
        risk_title="Dispute-resolution provision not detected; review if relevant",
        risk_description=(
            "A dispute-resolution-related reference was found, but a clear "
            "process was not detected in the contract text. This screening "
            "note does not determine whether a provision is required or "
            "whether the contract is deficient."
        ),
        reason=(
            "The text refers to disputes or a resolution forum, but no clear "
            "resolution process was detected."
        ),
        suggested_action=(
            "Review whether a dispute-resolution provision is relevant and "
            "whether the process or forum should be stated."
        ),
        confidence=0.58,
        provision_pattern=_DISPUTE_RESOLUTION_PROVISION,
        context_pattern=re.compile(
            r"\bdisput(?:e|es|e resolution)\b|\barbitration\b|"
            r"\bmediation\b|\blitigation\b|\bforum\b",
            re.IGNORECASE,
        ),
    ),
    _MissingProvisionRule(
        risk_category="Contract Duration",
        severity="Low",
        risk_title="Duration or expiry provision not detected; review if relevant",
        risk_description=(
            "A contract-duration-related reference was found, but a clear "
            "duration, expiry, or renewal term was not detected in the contract "
            "text. This screening note does not determine whether a provision "
            "is required or whether the contract is deficient."
        ),
        reason=(
            "The text refers to the term or duration of the agreement, but no "
            "clear duration or expiry term was detected."
        ),
        suggested_action=(
            "Review whether a duration or expiry provision is relevant and "
            "whether the start, length, and renewal terms should be clarified."
        ),
        confidence=0.55,
        provision_pattern=_DURATION_PROVISION,
        context_pattern=re.compile(
            r"\bterm\s+of\s+(?:this\s+)?(?:agreement|contract)\b|"
            r"\bcontract duration\b|\bexpiration date\b|\bexpiry date\b|"
            r"\brenewal\b|\bcommencement date\b|\beffective date\b",
            re.IGNORECASE,
        ),
    ),
)

_PAYMENT_FINDING = _ClauseRule(
    pattern=_PAYMENT_OBLIGATION,
    risk_category="Payment",
    severity="Medium",
    risk_title="Payment deadline may be unclear",
    risk_description=(
        "The clause requires payment, but no clearly payment-linked deadline "
        "was detected in the contract text reviewed."
    ),
    reason=(
        "The payment obligation was not matched to a defined number of days, "
        "due date, or other recognized payment timing elsewhere in the text."
    ),
    suggested_action=(
        "Consider stating a clear due date or a defined number of days for "
        "payment."
    ),
    confidence=0.72,
)


def _sentence_containing(text: str, start: int, end: int) -> str:
    """Return the exact source sentence containing a matched risk phrase."""
    sentence_start = start
    while sentence_start > 0 and text[sentence_start - 1] not in ".!?\n":
        sentence_start -= 1

    sentence_end = end
    while sentence_end < len(text) and text[sentence_end] not in ".!?\n":
        sentence_end += 1
    if sentence_end < len(text) and text[sentence_end] in ".!?":
        sentence_end += 1

    # Strip only surrounding whitespace; keep the evidence wording unchanged.
    return text[sentence_start:sentence_end].strip()


def _full_contract_text(contract: Contract, clauses: list[Clause]) -> str:
    """Combine stored preamble, headings, and clause text for document-wide checks."""
    parts = [contract.preamble or ""]
    parts.extend(
        "{}\n{}".format(clause.heading or "", clause.text) for clause in clauses
    )
    return "\n".join(part for part in parts if part)


def _has_payment_deadline(text: str) -> bool:
    """Find a deadline near payment-related wording, not an unrelated date."""
    # A payment reference and its deadline must occur in the same sentence
    # fragment and close enough to describe the same timing condition.
    fragments = re.split(r"(?<=[.!?])\s+|[;\n]+", text)
    for fragment in fragments:
        references = list(_PAYMENT_REFERENCE.finditer(fragment))
        deadlines = list(_PAYMENT_DEADLINE.finditer(fragment))
        for reference in references:
            for deadline in deadlines:
                distance = max(
                    0,
                    deadline.start() - reference.end(),
                    reference.start() - deadline.end(),
                )
                if distance <= 100:
                    return True

    return False


def _draft_from_clause_rule(
    rule: _ClauseRule,
    clause: Clause,
    match: re.Match,
) -> _FindingDraft:
    """Build a database-independent finding from a clause rule match."""
    return _FindingDraft(
        risk_category=rule.risk_category,
        severity=rule.severity,
        risk_title=rule.risk_title,
        risk_description=rule.risk_description,
        reason=rule.reason,
        suggested_action=rule.suggested_action,
        confidence=rule.confidence,
        evidence=_sentence_containing(clause.text, match.start(), match.end()),
        clause_id=clause.id,
    )


def _detect_clause_findings(
    clauses: list[Clause],
    full_text: str,
) -> list[_FindingDraft]:
    """Evaluate specific wording-based rules for each stored clause."""
    findings = []

    for clause in clauses:
        for rule in _CLAUSE_RULES:
            match = rule.pattern.search(clause.text)
            if match:
                findings.append(_draft_from_clause_rule(rule, clause, match))

        # A deadline in a different clause can apply if it explicitly refers to
        # payment and is close to the stated timing condition.
        payment_match = _PAYMENT_OBLIGATION.search(clause.text)
        if payment_match and not _has_payment_deadline(full_text):
            findings.append(
                _draft_from_clause_rule(_PAYMENT_FINDING, clause, payment_match)
            )

    return findings


def _detect_contract_findings(
    contract: Contract,
    clauses: list[Clause],
) -> list[_FindingDraft]:
    """Evaluate contextual provision checks without inferring contract type."""
    preamble = contract.preamble or ""
    full_text = _full_contract_text(contract, clauses)
    findings = []

    for rule in _MISSING_PROVISION_RULES:
        if rule.provision_pattern.search(full_text):
            continue

        # A provision is only noted when the contract text gives a reason to
        # review that topic; no contract-type assumptions are made.
        context_match = rule.context_pattern.search(preamble)
        context_source = preamble if context_match is not None else ""
        if context_match is None:
            for clause in clauses:
                context_text = "{}\n{}".format(clause.heading or "", clause.text)
                context_match = rule.context_pattern.search(context_text)
                if context_match is not None:
                    context_source = context_text
                    break

        if context_match is not None:
            findings.append(
                _FindingDraft(
                    risk_category=rule.risk_category,
                    severity=rule.severity,
                    risk_title=rule.risk_title,
                    risk_description=rule.risk_description,
                    reason=rule.reason,
                    suggested_action=rule.suggested_action,
                    confidence=rule.confidence,
                    evidence=_sentence_containing(
                        context_source,
                        context_match.start(),
                        context_match.end(),
                    ),
                    clause_id=None,
                )
            )

    ip_mentions = [
        (clause, match)
        for clause in clauses
        for match in [_INTELLECTUAL_PROPERTY.search(clause.text)]
        if match
    ]
    preamble_ip_match = _INTELLECTUAL_PROPERTY.search(preamble)
    if preamble_ip_match:
        ip_mentions.append((None, preamble_ip_match))

    for clause, match in ip_mentions:
        source_text = preamble if clause is None else clause.text
        has_clear_ownership = bool(_IP_OWNERSHIP.search(source_text))
        ambiguous_match = _UNCLEAR_IP_OWNERSHIP.search(source_text)
        if has_clear_ownership and not ambiguous_match:
            continue

        evidence_match = ambiguous_match or match
        evidence = _sentence_containing(
            source_text,
            evidence_match.start(),
            evidence_match.end(),
        )
        findings.append(
            _FindingDraft(
                risk_category="Intellectual Property",
                severity="Medium",
                risk_title="Intellectual property ownership may be unclear",
                risk_description=(
                    "The contract discusses intellectual property but does "
                    "not clearly identify its owner or disposition."
                ),
                reason=(
                    "The relevant text mentions intellectual property without "
                    "a clear ownership allocation."
                ),
                suggested_action=(
                    "Consider specifying ownership, permitted use, and any "
                    "assignment or license of intellectual property."
                ),
                confidence=0.68,
                evidence=evidence,
                clause_id=None if clause is None else clause.id,
            )
        )

    return findings


def _finding_signature(finding) -> tuple:
    """Return the stable fields used to avoid inserting the same finding twice."""
    return (
        finding.clause_id,
        finding.risk_category,
        finding.risk_title,
        finding.evidence,
    )


def _draft_signature(draft: _FindingDraft) -> tuple:
    """Build the same identity key for an unsaved finding draft."""
    return (
        draft.clause_id,
        draft.risk_category,
        draft.risk_title,
        draft.evidence,
    )


def analyze_contract_risks(contract_id: int) -> list[RiskFinding]:
    """Analyze a contract and save any newly detected risk findings.

    Re-analysis is additive and idempotent for findings with the same clause,
    category, title, and exact evidence. Existing findings are not deleted or
    updated, so Accepted and Resolved statuses are preserved. Findings that no
    longer match current rules remain as historical records.

    Args:
        contract_id: ID of the contract to analyze.

    Returns:
        The findings corresponding to current detections, including matching
        findings already present in the database.

    Raises:
        ValueError: If no contract with the supplied ID exists.
        Exception: Database errors are rolled back and then re-raised.
    """
    session = SessionLocal()

    try:
        contract = session.get(Contract, contract_id)
        if contract is None:
            raise ValueError(
                "Contract with ID {} does not exist.".format(contract_id)
            )

        clauses = session.scalars(
            select(Clause)
            .where(Clause.contract_id == contract_id)
            .order_by(Clause.document_order, Clause.id)
        ).all()

        contract_text = _full_contract_text(contract, clauses)
        drafts = _detect_clause_findings(clauses, contract_text)
        drafts.extend(_detect_contract_findings(contract, clauses))

        existing_findings = session.scalars(
            select(RiskFinding).where(RiskFinding.contract_id == contract_id)
        ).all()
        findings_by_signature = {
            _finding_signature(finding): finding for finding in existing_findings
        }

        detected_findings = []
        for draft in drafts:
            signature = _draft_signature(draft)
            existing = findings_by_signature.get(signature)
            if existing is not None:
                detected_findings.append(existing)
                continue

            finding = RiskFinding(
                contract_id=contract_id,
                clause_id=draft.clause_id,
                risk_category=draft.risk_category,
                severity=draft.severity,
                risk_title=draft.risk_title,
                risk_description=draft.risk_description,
                evidence=draft.evidence,
                reason=draft.reason,
                suggested_action=draft.suggested_action,
                confidence=draft.confidence,
                status="Open",
            )
            session.add(finding)
            findings_by_signature[signature] = finding
            detected_findings.append(finding)

        session.commit()
        # Refresh before closing so returned ORM objects remain readable.
        for finding in detected_findings:
            session.refresh(finding)
        return detected_findings

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()
