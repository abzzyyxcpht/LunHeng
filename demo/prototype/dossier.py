"""Compact archive index for saved sessions.

The archive shows what each saved review actually contains: material identity,
ticket counts, severity, evidence coverage and version depth. Summaries are
derived from the stored payload with the same read-only counters used by the
quality cockpit, so the archive and the cockpit never disagree.
"""
from __future__ import annotations

import json

from prototype.insights import build_insights

SCHEMA = 'lunheng.dossier.v1'


def summarize_session(row):
    """Summarize one stored row; malformed records degrade instead of failing the list."""
    sid = row.get('id') or ''
    summary = {
        'id': sid,
        'title': row.get('title') or '未命名会话',
        'version': row.get('version'),
        'saved_at': row.get('saved_at'),
        'readable': False,
        'material_title': '',
        'pages': None,
        'source_documents': 0,
        'findings_total': 0,
        'confirmed': 0,
        'unverified': 0,
        'resolved': 0,
        'high_open': 0,
        'anchored_coverage': None,
        'resolution_rate': None,
        'history_reviews': 0,
        'chain_head': '',
        'has_revision': False,
        'has_counterevidence': False,
        'has_panel': False,
    }
    try:
        payload = row.get('payload')
        if isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict):
            return summary
        review = payload.get('review')
        if not isinstance(review, dict) or not isinstance(review.get('input_snapshot'), dict):
            return summary
        insights = build_insights(review['input_snapshot'], review, payload.get('history'),
                                  payload.get('provenance'))
        findings = insights['findings']
        events = review.get('events') or []
        head = events[-1].get('hash') if events and isinstance(events[-1], dict) else ''
        summary.update(
            readable=True,
            material_title=insights['material']['title'],
            pages=insights['material']['pages'],
            source_documents=insights['material']['source_documents'],
            findings_total=findings['total'],
            confirmed=findings['by_status']['confirmed'],
            unverified=findings['by_status']['unverified'],
            resolved=findings['by_status']['resolved'],
            high_open=findings['high_open'],
            anchored_coverage=insights['evidence']['anchored_coverage'],
            resolution_rate=insights['resolution']['rate'],
            history_reviews=insights['versions']['history_reviews'],
            chain_head=head,
            has_revision=payload.get('revision') is not None,
            has_counterevidence=payload.get('counterevidence') is not None,
            has_panel=payload.get('expert_panel') is not None,
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return summary
    return summary


def build_dossier(store, limit=100):
    rows = store.recent(limit)
    sessions = [summarize_session(row) for row in rows]
    return {
        'schema': SCHEMA,
        'sessions': sessions,
        'total': len(sessions),
        'partial': len(sessions) >= limit,
    }
