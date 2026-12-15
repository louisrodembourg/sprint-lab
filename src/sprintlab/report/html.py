"""Static, self-contained HTML report (Jinja2, autoescaped) in French or English."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from sprintlab.metrics import start  # noqa: F401  (registers the metric names)
from sprintlab.metrics.core import REGISTRY
from sprintlab.report.model import Report
from sprintlab.report.svg import chart_data, line_chart

Lang = Literal["fr", "en"]
TEMPLATES = Path(__file__).parent / "templates"

TEXT: dict[str, dict[Lang, str]] = {
    "title": {"en": "Block start analysis", "fr": "Analyse du départ"},
    "verdict_ok": {"en": "Analysis complete", "fr": "Analyse terminée"},
    "verdict_inconclusive": {"en": "Inconclusive", "fr": "Non concluant"},
    "disclaimer": {
        "en": "Indications, not a coach's verdict. Every value carries an uncertainty and a "
        "confidence; references come from small published samples.",
        "fr": "Des indications, pas le verdict d'un entraîneur. Chaque valeur a une incertitude et "
        "une confiance ; les références viennent de petits échantillons publiés.",
    },
    "advice": {"en": "Priorities", "fr": "Priorités"},
    "no_advice": {
        "en": "No deviation exceeds both one reference SD and the measurement uncertainty.",
        "fr": "Aucun écart ne dépasse à la fois 1 écart-type de la référence et "
        "l'incertitude de mesure.",
    },
    "measured": {"en": "Measured", "fr": "Mesuré"},
    "elite": {"en": "Reference", "fr": "Référence"},
    "deviation": {"en": "Deviation", "fr": "Écart"},
    "why": {"en": "Why it matters", "fr": "Pourquoi c'est important"},
    "cue": {"en": "Cue", "fr": "Consigne"},
    "drill": {"en": "Drill", "fr": "Exercice"},
    "confidence": {"en": "Confidence", "fr": "Confiance"},
    "priority": {"en": "Priority", "fr": "Priorité"},
    "calculation": {"en": "Calculation", "fr": "Calcul"},
    "cue_evidence": {
        "en": "Cue: evidence level {level}, {source}.",
        "fr": "Consigne : niveau de preuve {level}, {source}.",
    },
    "curves": {"en": "Angles during the start", "fr": "Angles pendant le départ"},
    "curves_table": {"en": "Show the data as a table", "fr": "Voir les données en tableau"},
    "video": {"en": "Annotated video", "fr": "Vidéo annotée"},
    "metrics": {"en": "All metrics", "fr": "Toutes les métriques"},
    "metric": {"en": "Metric", "fr": "Métrique"},
    "value": {"en": "Value", "fr": "Valeur"},
    "reading": {"en": "Reading", "fr": "Lecture"},
    "events": {"en": "Detected events", "fr": "Événements détectés"},
    "event": {"en": "Event", "fr": "Événement"},
    "qc": {"en": "Video quality", "fr": "Qualité de la vidéo"},
    "check": {"en": "Check", "fr": "Contrôle"},
    "status": {"en": "Status", "fr": "Statut"},
    "provenance": {"en": "Provenance", "fr": "Provenance"},
    "no_norm": {"en": "no norm", "fr": "pas de norme"},
    "not_measured": {"en": "not measured", "fr": "non mesuré"},
    "above": {"en": "above", "fr": "au-dessus"},
    "below": {"en": "below", "fr": "en dessous"},
    "better": {"en": "better side", "fr": "côté favorable"},
    "worse": {"en": "worse side", "fr": "côté défavorable"},
    "within": {"en": "within 1 SD", "fr": "dans 1 ET"},
    "off target": {"en": "off target", "fr": "hors cible"},
    "significant": {"en": "significant", "fr": "significatif"},
    "time": {"en": "Time (s)", "fr": "Temps (s)"},
    "noise": {"en": "keypoint noise", "fr": "bruit des keypoints"},
    "warnings": {"en": "Warnings", "fr": "Avertissements"},
    "more_advice": {"en": "Other significant deviations", "fr": "Autres écarts significatifs"},
    "left": {"en": "left", "fr": "gauche"},
    "right": {"en": "right", "fr": "droite"},
    "colon": {"en": ":", "fr": " :"},
    "sd": {"en": "SD", "fr": "ET"},
    "start_blocks": {"en": "block start", "fr": "départ en blocs"},
    "start_three_point": {"en": "three-point start", "fr": "départ trois appuis"},
    "block_ref": {"en": "reference from another start", "fr": "réf. d'un autre type de départ"},
    "importance": {"en": "importance", "fr": "importance"},
    "transfer": {"en": "other-start weight", "fr": "poids autre départ"},
    "measurement": {"en": "measurement", "fr": "mesure"},
    "reliability": {"en": "norm reliability", "fr": "fiabilité de la norme"},
    "high": {"en": "high", "fr": "haute"},
    "medium": {"en": "medium", "fr": "moyenne"},
    "low": {"en": "low", "fr": "basse"},
    "frame": {"en": "frame", "fr": "image"},
    "side": {"en": "side", "fr": "côté"},
    "qc_ok": {"en": "ok", "fr": "ok"},
    "qc_warn": {"en": "warning", "fr": "avertissement"},
    "qc_fail": {"en": "fail", "fr": "échec"},
    "message_en": {"en": "", "fr": "Message (en anglais)"},
}

#: Advice shown as detailed cards; the others are listed in a compact table.
TOP_CARDS = 5
_UNITS = {"deg": "°", "s": " s", "m": " m", "ratio": ""}


EVENT_NAMES: dict[str, dict[Lang, str]] = {
    "start_signal": {"en": "start signal", "fr": "signal de départ"},
    "set_start": {"en": "set position", "fr": "position « prêts »"},
    "first_movement": {"en": "first movement", "fr": "premier mouvement"},
    "rear_foot_off": {"en": "rear foot off", "fr": "décollage pied arrière"},
    "front_foot_off": {"en": "front foot off (block exit)", "fr": "décollage pied avant (sortie)"},
    "touchdown": {"en": "touchdown", "fr": "pose du pied"},
    "toe_off": {"en": "toe-off", "fr": "décollage"},
}


def _t(lang: Lang) -> dict[str, str]:
    return {k: v[lang] for k, v in TEXT.items()}


def metric_name(metric_id: str, lang: Lang) -> str:
    spec = REGISTRY.get(metric_id)
    if spec is None:
        return metric_id
    return spec.name_en if lang == "en" else spec.name_fr


def render_html(report: Report, lang: Lang = "fr") -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["num"] = lambda v, digits=3: "—" if v is None else f"{v:.{digits}g}"
    env.filters["unit"] = lambda u: _UNITS.get(u, f" {u}")
    template = env.get_template("report.html.j2")
    chart = (
        Markup(line_chart(report.curves, report.events, lang))  # svg.py escapes all text
        if report.events is not None
        else Markup("")
    )
    comparisons = {c.metric.metric_id: c for c in report.comparisons}
    return template.render(
        r=report,
        lang=lang,
        T=_t(lang),
        name=lambda m: metric_name(m, lang),
        event_name=lambda e: EVENT_NAMES.get(e, {}).get(lang, e),
        comparisons=comparisons,
        chart=chart,
        top_cards=TOP_CARDS,
        chart_json=Markup(json.dumps(chart_data(report.curves, lang)).replace("</", "<\\/")),
    )


def write_html(report: Report, path: Path, lang: Lang = "fr") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(report, lang), encoding="utf-8")
    return path
