"""One-page PDF of a single connection request, the sheet a planner files with it.

Every number is recalculated here: the verdict and limiting values by engine.assess, the further
checks by rules4105 and shortcircuit, the measure by fixes.fixes_for. Status is a shape plus a word.
"""
import io
import math
from datetime import date

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Flowable, Paragraph, Table, TableStyle

from . import engine, fixes, rules4105, shortcircuit
from .models import StudyInput, StudyLimits, UncertaintySweep
from .network import build_network, study_profile, topology
from .report import VERDICT

_DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans"


def _fonts():
    try:
        pdfmetrics.registerFont(TTFont("DejaVu", _DEJAVU + ".ttf"))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", _DEJAVU + "-Bold.ttf"))
    except (TTFError, OSError):
        return "Helvetica", "Helvetica-Bold"
    pdfmetrics.registerFontFamily("DejaVu", normal="DejaVu", bold="DejaVu-Bold", italic="DejaVu", boldItalic="DejaVu-Bold")
    return "DejaVu", "DejaVu-Bold"


FONT, BOLD = _fonts()
WINANSI = {"−": "-", "φ": "phi", "→": "->", "≤": "<=", "≥": ">="}   # Helvetica has no glyph for these
INK, MUTED, RULE, PANEL = colors.HexColor("#1B2B2A"), colors.HexColor("#5B6B69"), colors.HexColor("#C9D3D1"), colors.HexColor("#F1F5F4")
ACCENT = colors.HexColor("#0F5E5A")
LEVEL = {"within_limits_all_samples": "fits", "mixed_across_samples": "check", "violation_all_samples": "fail", "indeterminate": "none"}
COLOUR = {"fits": colors.HexColor("#1E7B4F"), "check": colors.HexColor("#B26A00"), "fail": colors.HexColor("#B3261E"), "none": MUTED}
HOLDS = "within_limits_all_samples"

TEXT = {
    "en": {
        "title": "Preliminary grid connection assessment", "reference": "Reference", "date": "Date", "study": "Study hash",
        "network": "Network", "model": "model", "request": "Request", "device": "Device", "ev": "EV charger", "pv": "PV system",
        "power": "Power", "point": "Connection point", "point_fmt": "{bus} · feeder {feeder} · {dist} m from the station",
        "phases": "Phases", "1": "single-phase", "3": "three-phase", "applicant": "Applicant",
        "earlier": "Earlier approved requests", "included": "{n} included in the model", "measures": "Measures in the model", "verdict": "Verdict",
        "words": dict(VERDICT), "fits": "Fits", "fail": "Does not fit", "failed": "Calculation failed",
        "closest": "Closest limit", "binding": "Binding limit",
        "sentence": "{head}: {q} at {where}, {value} against the limit of {limit}, margin {margin} ({case}).",
        "mixed": " It holds at {ok} % household load and not at {bad} %.",
        "no_result": "At least one power flow could not be solved, so no limit can be stated.",
        "case": {"high_demand": "high-demand case", "high_generation": "high-generation case"},
        "load": "{load} % household load",
        "kinds": {"voltage_low": "Lowest voltage", "voltage_high": "Highest voltage", "line_loading": "Cable loading",
                  "transformer_loading": "Transformer loading"},
        "limiting": "Limiting values", "quantity": "Quantity", "where": "Where", "value": "Value", "limit": "Limit",
        "margin": "Margin", "pp": "pp", "trafo_load": "Transformer loading", "cable_load": "Highest cable loading",
        "station": "Station, {kva} kVA", "chart": "Voltage along the feeder from the station to {bus}",
        "x": "Distance from the station (m)", "y": "Voltage (p.u.)", "before": "Before the request",
        "after": "With the request", "limit_line": "Limit {v} p.u.", "checks": "Further checks", "check": "Check",
        "result": "Result",
        "rule3": "Voltage change from all generation, 3 % rule (VDE-AR-N 4105); largest PV within the rule {kw}",
        "rule46": "Single-phase connection at most 4.6 kVA ({std})",
        "phase_low": "Lowest phase voltage when connected single-phase (phase {phase}, {bus})",
        "phase_high": "Highest phase voltage when connected single-phase (phase {phase}, {bus})",
        "unbalance": "Voltage unbalance when connected single-phase (2 % screening value from EN 50160)",
        "feeder_fuse": "Feeder fuse {a} A{assumed} carries the load (highest current in the feeder)",
        "connection_fuse": "House connection fuse {a} A{assumed} trips on a fault at {bus} (smallest fault current)",
        "assumed": " (assumed)", "switchgear": "Station switchgear withstands the largest fault current",
        "short_circuit": "Short-circuit and fuse checks", "check_word": "Check",
        "sc_note": {"check": "A short-circuit check fails only against a value this tool assumed (a fuse size or the switchgear rating). Repeat it with the operator's real data.",
                    "fails": "A short-circuit check fails against a fuse size or switchgear rating entered for this check."},
        "check_failed": "{name}: calculation failed", "measure": "Recommended measure", "no_measure": "No measure needed.",
        "no_measure_why": "The request stays inside every limit in every tested case.",
        "no_fix": "No calculated measure fits on its own. An engineer has to review the request.",
        "fixed": "Calculated with this measure: fits in every tested case (study {hash}).",
        "fix_titles": {}, "fix_whys": {},
        "assumptions": "Assumptions",
        "notice": "Preliminary study on a public benchmark network (SimBench), not a real grid. Not a binding statement by a grid operator.",
    },
    "de": {
        "title": "Vorläufige Netzanschlussprüfung", "reference": "Aktenzeichen", "date": "Datum", "study": "Studien-Hash",
        "network": "Netz", "model": "Modell", "request": "Anfrage", "device": "Anlage", "ev": "Ladeeinrichtung",
        "pv": "PV-Anlage", "power": "Leistung", "point": "Anschlusspunkt",
        "point_fmt": "{bus} · Abgang {feeder} · {dist} m von der Station", "phases": "Anschluss", "1": "einphasig",
        "3": "dreiphasig", "applicant": "Antragsteller", "earlier": "Frühere Genehmigungen", "included": "{n} im Modell berücksichtigt",
        "measures": "Maßnahmen im Modell", "verdict": "Ergebnis",
        "words": {"within_limits_all_samples": "zulässig", "mixed_across_samples": "Prüfung erforderlich",
                  "violation_all_samples": "nicht zulässig", "indeterminate": "Berechnung fehlgeschlagen"},
        "fits": "zulässig", "fail": "nicht zulässig", "failed": "Berechnung fehlgeschlagen",
        "closest": "Nächster Grenzwert", "binding": "Maßgebender Grenzwert",
        "sentence": "{head}: {q} an {where}, {value} bei einem Grenzwert von {limit}, Reserve {margin} ({case}).",
        "mixed": " Bei {ok} % Haushaltslast wird er eingehalten, bei {bad} % nicht.",
        "no_result": "Mindestens ein Lastfluss ließ sich nicht lösen; ein Grenzwert kann nicht angegeben werden.",
        "case": {"high_demand": "Starklastfall", "high_generation": "Starkeinspeisefall"},
        "load": "{load} % Haushaltslast",
        "kinds": {"voltage_low": "Niedrigste Spannung", "voltage_high": "Höchste Spannung",
                  "line_loading": "Kabelauslastung", "transformer_loading": "Transformatorauslastung"},
        "limiting": "Maßgebende Werte", "quantity": "Größe", "where": "Ort", "value": "Wert", "limit": "Grenzwert",
        "margin": "Reserve", "pp": "%-Pkt.", "trafo_load": "Auslastung Transformator",
        "cable_load": "Höchste Kabelauslastung", "station": "Station, {kva} kVA",
        "chart": "Spannung entlang des Abgangs von der Station bis {bus}", "x": "Entfernung von der Station (m)",
        "y": "Spannung (p.u.)", "before": "Vor der Anfrage", "after": "Mit der Anfrage", "limit_line": "Grenzwert {v} p.u.",
        "checks": "Weitere Prüfungen", "check": "Prüfung", "result": "Ergebnis",
        "rule3": "Spannungsänderung aller Erzeugungsanlagen, 3-%-Regel (VDE-AR-N 4105); größte zulässige PV-Anlage {kw}",
        "rule46": "Einphasiger Anschluss höchstens 4,6 kVA ({std})",
        "phase_low": "Niedrigste Strangspannung bei einphasigem Anschluss (Phase {phase}, {bus})",
        "phase_high": "Höchste Strangspannung bei einphasigem Anschluss (Phase {phase}, {bus})",
        "unbalance": "Unsymmetrie der Spannung bei einphasigem Anschluss (Prüfwert 2 % aus EN 50160)",
        "feeder_fuse": "Abgangssicherung {a} A{assumed} trägt die Last (höchster Strom im Abgang)",
        "connection_fuse": "Hausanschlusssicherung {a} A{assumed} löst bei Fehler an {bus} aus (kleinster Kurzschlussstrom)",
        "assumed": " (angenommen)", "switchgear": "Schaltanlage der Station hält dem größten Kurzschlussstrom stand",
        "short_circuit": "Kurzschluss- und Sicherungsprüfungen", "check_word": "Prüfung erforderlich",
        "sc_note": {"check": "Eine Kurzschlussprüfung scheitert nur an einem hier angenommenen Wert (Sicherungsgröße oder Bemessungswert der Schaltanlage). Mit den echten Daten des Netzbetreibers wiederholen.",
                    "fails": "Eine Kurzschlussprüfung scheitert an einer für diese Prüfung eingegebenen Sicherungsgröße oder Schaltanlagen-Bemessung."},
        "check_failed": "{name}: Berechnung fehlgeschlagen", "measure": "Empfohlene Maßnahme",
        "no_measure": "Keine Maßnahme erforderlich.",
        "no_measure_why": "Die Anfrage hält in jedem untersuchten Fall alle Grenzwerte ein.",
        "no_fix": "Keine berechnete Maßnahme reicht allein aus. Die Anfrage muss von einer Fachkraft geprüft werden.",
        "fixed": "Mit dieser Maßnahme berechnet: in jedem untersuchten Fall zulässig (Studie {hash}).",
        "fix_titles": {"limit_power": "Leistung der Anlage auf {p} begrenzen",
                       "dim": "Steuerung durch den Netzbetreiber auf {dim} bei Netzengpass (§14a EnWG)",
                       "reactive": "Wechselrichter bezieht Blindleistung (cos φ {cos})",
                       "parallel_cable": "Zweites Kabel von der Station bis zu diesem Anschlusspunkt verlegen",
                       "tap": "Stufenschalter des Transformators um eine Stufe verstellen ({percent} %)",
                       "reinforce": "Straßenkabel durch ein stärkeres Kabel ersetzen (150 mm²)"},
        "fix_whys": {"limit_power": "Größte Leistung in 0,1-kW-Schritten, die in jedem untersuchten Fall alle Grenzwerte einhält.",
                     "dim": "§14a EnWG erlaubt eine zeitweise Steuerung von Ladeeinrichtungen auf nicht weniger als 4,2 kW.",
                     "reactive": "Blindleistungsbezug senkt die Spannungsanhebung etwas und erhöht den Kabelstrom.",
                     "parallel_cable": "Zwei parallele Kabel halbieren den Widerstand bis zum Anschlusspunkt.",
                     "tap": "Der Transformator verschiebt alle Spannungen im Netz; das hilft einem Fall und kostet Reserve im anderen.",
                     "reinforce": "Ein stärkeres Kabel hat etwa ein Drittel des Widerstands."},
        "assumptions": "Annahmen (englisch)",
        "notice": "Vorläufige Untersuchung an einem öffentlichen Benchmark-Netz (SimBench), kein reales Netz. Keine verbindliche Auskunft eines Netzbetreibers.",
    },
}


def _safe(text):
    text = "".join(ch for ch in str(text) if ch.isprintable() or ch == "\u00a0")
    if FONT == "Helvetica":
        for a, b in WINANSI.items():
            text = text.replace(a, b)
    return text


def _n(x, digits, lang):
    s = f"{x:.{digits}f}"
    if float(s) == 0:
        s = s.lstrip("-")
    s = s.replace("-", "−")
    return _safe(s.replace(".", ",") if lang == "de" else s)


def _g(x, lang):
    return f"{x:g}".replace(".", ",") if lang == "de" else f"{x:g}"


def _style(size, bold=False, colour=INK, leading=None):
    return ParagraphStyle("s", fontName=BOLD if bold else FONT, fontSize=size, leading=leading or size * 1.22, textColor=colour)


def _p(text, style, width=None, lines=None):
    """A paragraph of plain text (escaped), cut with an ellipsis to at most `lines` lines."""
    def make(t):
        return Paragraph(_safe(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)
    para = make(text)
    if width is None or lines is None or para.wrap(width, 1e4)[1] <= lines * style.leading + 0.5:
        return para
    low, high = 0, len(text)
    while high - low > 1:
        middle = (low + high) // 2
        if make(text[:middle].rstrip() + "…").wrap(width, 1e4)[1] <= lines * style.leading + 0.5:
            low = middle
        else:
            high = middle
    return make(text[:low].rstrip() + "…")


def _shape(c, level, x, y, s):
    """Status mark in an s x s box with lower-left corner (x, y): circle, diamond, triangle; square outline if failed."""
    c.saveState()
    c.setFillColor(COLOUR[level]); c.setStrokeColor(COLOUR[level])
    if level == "fits":
        c.circle(x + s / 2, y + s / 2, s / 2, stroke=0, fill=1)
    elif level == "none":
        c.setLineWidth(max(s / 8, 0.8)); c.rect(x + s * 0.1, y + s * 0.1, s * 0.8, s * 0.8, stroke=1, fill=0)
    else:
        path = c.beginPath()
        points = ((x + s / 2, y), (x + s, y + s / 2), (x + s / 2, y + s), (x, y + s / 2)) if level == "check" else \
                 ((x, y + s * 0.07), (x + s, y + s * 0.07), (x + s / 2, y + s * 0.93))
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.close()
        c.drawPath(path, stroke=0, fill=1)
    c.restoreState()


class _Status(Flowable):
    """Shape and word on one line; the word shrinks to fit the cell."""
    def __init__(self, level, word, size=8.0):
        super().__init__()
        self.level, self.word, self.size = level, _safe(word), size

    def wrap(self, width, height):
        room = max(width - self.size - 4, 10)
        self.font = min(self.size, room / max(pdfmetrics.stringWidth(self.word, BOLD, 1), 1))
        return width, self.size + 2

    def draw(self):
        _shape(self.canv, self.level, 0, 1, self.size * 0.9)
        self.canv.setFont(BOLD, self.font); self.canv.setFillColor(COLOUR[self.level])
        self.canv.drawString(self.size + 3, 1 + (self.size * 0.9 - self.font * 0.7) / 2, self.word)


def _ticks(low, high, count=5):
    raw = (high - low) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw - 1e-12)
    first = math.ceil(low / step - 1e-9) * step
    return [first + i * step for i in range(int((high - first) / step + 1e-9) + 1)], step


def _chart(points, limit, width, height, T, lang):
    """Voltage over distance: dashed before, solid with markers after, dotted limit; legend by line style."""
    d = Drawing(width, height)
    left, right, bottom, top = 44, 10, 30, 22
    pw, ph = width - left - right, height - bottom - top
    xs = [p[0] for p in points]
    values = [v for p in points for v in p[1:]] + [limit]
    span = max(max(values) - min(values), 0.01)
    y_low, y_high = min(values) - span * 0.12, max(values) + span * 0.12
    x_high = max(max(xs), 1.0)
    x_ticks, _ = _ticks(0, x_high, 6)
    y_ticks, y_step = _ticks(y_low, y_high, 5)
    digits = 2 if round(y_step, 2) == round(y_step, 6) else 3
    X = lambda v: left + v / x_high * pw
    Y = lambda v: bottom + (v - y_low) / (y_high - y_low) * ph
    for t in y_ticks:
        d.add(Line(left, Y(t), left + pw, Y(t), strokeColor=PANEL, strokeWidth=0.6))
        d.add(String(left - 4, Y(t) - 2.5, _n(t, digits, lang), fontName=FONT, fontSize=6.5, fillColor=MUTED, textAnchor="end"))
    for t in x_ticks:
        if t <= x_high + 1e-9:
            d.add(Line(X(t), bottom, X(t), bottom - 3, strokeColor=MUTED, strokeWidth=0.6))
            d.add(String(X(t), bottom - 11, _n(t, 0, lang), fontName=FONT, fontSize=6.5, fillColor=MUTED, textAnchor="middle"))
    d.add(Line(left, bottom, left + pw, bottom, strokeColor=MUTED, strokeWidth=0.7))
    d.add(Line(left, bottom, left, bottom + ph, strokeColor=MUTED, strokeWidth=0.7))
    d.add(String(left + pw / 2, 4, _safe(T["x"]), fontName=FONT, fontSize=7, fillColor=INK, textAnchor="middle"))
    label = String(0, 0, _safe(T["y"]), fontName=FONT, fontSize=7, fillColor=INK, textAnchor="middle")
    group = Group(label); group.transform = (0, 1, -1, 0, 9, bottom + ph / 2)
    d.add(group)
    limit_style = dict(strokeColor=COLOUR["fail"], strokeWidth=1, strokeDashArray=[1.2, 1.8])
    before_style = dict(strokeColor=MUTED, strokeWidth=1.1, strokeDashArray=[4, 2.5])
    after_style = dict(strokeColor=ACCENT, strokeWidth=1.6)
    d.add(Line(left, Y(limit), left + pw, Y(limit), **limit_style))
    d.add(PolyLine([c for p in points for c in (X(p[0]), Y(p[1]))], **before_style))
    d.add(PolyLine([c for p in points for c in (X(p[0]), Y(p[2]))], **after_style))
    for p in points:
        d.add(Circle(X(p[0]), Y(p[2]), 1.6, fillColor=ACCENT, strokeColor=None))
    x = left
    for text, style, marker in ((T["before"], before_style, False), (T["after"], after_style, True),
                                (T["limit_line"].format(v=_n(limit, 2, lang)), limit_style, False)):
        d.add(Line(x, height - 8, x + 22, height - 8, **style))
        if marker:
            d.add(Circle(x + 11, height - 8, 1.6, fillColor=ACCENT, strokeColor=None))
        d.add(String(x + 26, height - 10.5, _safe(text), fontName=FONT, fontSize=7, fillColor=INK))
        x += 34 + pdfmetrics.stringWidth(_safe(text), FONT, 7) + 14
    return d


def _value(c, lang, volts=None):
    if c["unit"] == "pu":
        return f"{_n(c['value'], 4, lang)}\u00a0p.u." + (f" ({_n(c['value'] * volts, 1, lang)}\u00a0V)" if volts else "")
    return f"{_n(c['value'], 1, lang)}\u00a0%"


def _limit(c, lang):
    return f"{_n(c['limit'], 2, lang)}\u00a0p.u." if c["unit"] == "pu" else f"{_n(c['limit'], 0, lang)}\u00a0%"


def _margin(c, lang, T):
    return f"{_n(c['margin'] * (100 if c['unit'] == 'pu' else 1), 2, lang)}\u00a0{T['pp']}"


def _try(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError:
        return None


def _fix_text(option, T, lang, topo):
    key = option["key"]
    if key not in T["fix_titles"]:
        return option["title"], option["why"]
    tap = (topo["station"].get("tap") or {}).get("step_percent", 0)
    values = {"p": f"{_g(option['p'], lang)} kW", "dim": f"{_g(fixes.DIM_KW, lang)} kW",
              "cos": _n(fixes.COS_PHI, 2, lang), "percent": _g(tap, lang)}
    return T["fix_titles"][key].format(**values), T["fix_whys"][key]


def build(network_id, request, existing=(), measures=(), phases=3, lang="en", reference="", applicant=""):
    """The one-page PDF as bytes. The request and the earlier approved requests are calculated here."""
    if lang not in TEXT or phases not in (1, 3):
        raise ValueError("lang must be en or de and phases 1 or 3")
    T = TEXT[lang]
    existing, measures = tuple(existing), tuple(measures)
    profile, topo = study_profile(network_id), topology(network_id)
    limits = StudyLimits(**profile["limits"])
    result = engine.assess(StudyInput(network_id=network_id, request=request, existing=existing, measures=measures,
                                      limits=limits, uncertainty=UncertaintySweep(**profile["sweep"])))
    robustness = result["summary"]["robustness"]
    level = LEVEL[robustness]
    relevant = "high_demand" if request.kind == "ev" else "high_generation"
    case = binding = None
    if result["status"] == "ok":
        case = min((c for c in result["cases"] if c["scenario"] == relevant),
                   key=lambda c: c["proposed"]["controlling_constraint"]["normalized_margin"])
        binding = case["proposed"]["controlling_constraint"]
    buses = {b["id"]: b for b in topo["buses"]}
    net = build_network(network_id)
    volts = {str(net.bus.at[i, "name"]): float(net.bus.at[i, "vn_kv"]) * 1000 / math.sqrt(3) for i in net.bus.index}
    vc = _try(rules4105.voltage_change, network_id, request, existing=existing, measures=measures) if request.kind == "pv" else None
    ph = _try(rules4105.phase_check, network_id, request, phases=1, existing=existing, measures=measures) if phases == 1 else None
    sc = _try(shortcircuit.check, network_id, request, existing=existing, measures=measures)
    fix = None
    if robustness in ("mixed_across_samples", "violation_all_samples"):
        options = fixes.fixes_for(request, limits=limits, network_id=network_id, existing=existing, applied=measures)["fixes"]
        fix = next((o for o in options if o["holds"]), False)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=1)
    c.setTitle(_safe(T["title"])); c.setAuthor("GRIDFORM Connect"); c.setSubject(f"{request.bus_id} {request.kind} {request.p_kw:g} kW")
    page_w, page_h = A4
    margin = 36
    x0, width = margin, page_w - 2 * margin
    top = page_h - margin

    def put(flow, x, y, w):
        _, h = flow.wrap(w, 1e4)
        flow.drawOn(c, x, y - h)
        return h

    def heading(text, y):
        c.setFont(BOLD, 9); c.setFillColor(ACCENT)
        c.drawString(x0, y - 8.5, _safe(text))
        return y - 13

    def table(rows, widths, y, head=True, size=7.6):
        t = Table(rows, colWidths=widths)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                 ("TOPPADDING", (0, 0), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE)]
        if head:
            style += [("BACKGROUND", (0, 0), (-1, 0), PANEL), ("LINEBELOW", (0, 0), (-1, 0), 0.7, MUTED)]
        t.setStyle(TableStyle(style))
        return y - put(t, x0, y, width)

    small, small_b, small_m = _style(7.6), _style(7.6, True), _style(7.6, colour=MUTED)

    def cell(text, w, style=small, lines=2):
        return _p(text, style, w - 6, lines)

    # 1 header
    c.setFont(BOLD, 9); c.setFillColor(ACCENT); c.drawString(x0, top - 9, "GRIDFORM Connect")
    title = _safe(T["title"])
    c.setFont(BOLD, min(19, width / pdfmetrics.stringWidth(title, BOLD, 1))); c.setFillColor(INK)
    c.drawString(x0, top - 32, title)
    meta = [(T["reference"], reference or "—"), (T["date"], date.today().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d")),
            (T["study"], result["provenance"]["study_hash"][:8]),
            (T["network"], f"{topo['name']} ({T['model']} {topo['model_hash'][:8]})")]
    widths = [150, 70, 70, width - 290]
    meta_t = Table([[cell(k, w, small_m, 1) for (k, _), w in zip(meta, widths)], [cell(v, w, small, 2) for (_, v), w in zip(meta, widths)]],
                   colWidths=widths)
    meta_t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    y = top - 42 - put(meta_t, x0, top - 42, width) - 5
    c.setStrokeColor(ACCENT); c.setLineWidth(1.2); c.line(x0, y, x0 + width, y)
    y -= 10

    # 2 request and 3 verdict, side by side
    left_w, gap = 250, 14
    right_x, right_w = x0 + left_w + gap, width - left_w - gap
    bus = buses.get(request.bus_id, {})
    power = f"{_g(request.p_kw, lang)} kW" + (f", {_n(request.q_kvar, 1, lang)} kvar" if request.q_kvar else "")
    rows = [(T["device"], T[request.kind]), (T["power"], power),
            (T["point"], T["point_fmt"].format(bus=request.bus_id, feeder=bus.get("feeder", "—"), dist=_n(bus.get("dist_m", 0), 0, lang))),
            (T["phases"], T[str(phases)])]
    if applicant:
        rows.append((T["applicant"], applicant))
    rows.append((T["earlier"], T["included"].format(n=len(existing))))
    if measures:
        rows.append((T["measures"], ", ".join(f"tap {m.steps:+d}" if m.kind == "tap_step" else f"{m.sn_kva} kVA" if m.kind == "transformer_size"
                                           else f"2× cable {m.from_bus or 'station'} → {m.to_bus}" for m in measures)))
    y_box = heading(T["request"], y)
    req_t = Table([[cell(k, 92, small_m, 2), cell(v, left_w - 92, small, 2)] for k, v in rows], colWidths=[92, left_w - 92])
    req_t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                               ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), PANEL),
                               ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.white)]))
    req_h = put(req_t, x0, y_box, left_w)

    c.setFont(BOLD, 9); c.setFillColor(ACCENT); c.drawString(right_x, y - 8.5, _safe(T["verdict"]))
    word = _safe(T["words"][robustness])
    mark = 22
    word_size = min(17, (right_w - mark - 10) / pdfmetrics.stringWidth(word, BOLD, 1))
    _shape(c, level, right_x, y_box - mark - 2, mark)
    c.setFont(BOLD, word_size); c.setFillColor(COLOUR[level])
    c.drawString(right_x + mark + 8, y_box - mark / 2 - 2 - word_size * 0.35, word)
    if binding:
        loads = lambda ok: ", ".join(str(round(s["load_multiplier"] * 100)) for s in result["summary"]["sample_verdicts"] if s["within_limits"] == ok)
        q = T["kinds"][binding["kind"]]
        sentence = T["sentence"].format(
            head=T["closest"] if robustness == HOLDS else T["binding"], q=q if lang == "de" else q[0].lower() + q[1:],
            where=binding["element"], value=_value(binding, lang), limit=_limit(binding, lang), margin=_margin(binding, lang, T),
            case=f"{T['case'][case['scenario']]}, {T['load'].format(load=round(case['load_multiplier'] * 100))}")
        if robustness == "mixed_across_samples":
            sentence += T["mixed"].format(ok=loads(True), bad=loads(False))
    else:
        sentence = T["no_result"]
    verdict_h = mark + 8 + put(_p(sentence, _style(8.4, leading=10.8), right_w, 6), right_x, y_box - mark - 8, right_w)
    y = y_box - max(req_h, verdict_h) - 12

    # 4 limiting values
    if case:
        trafo = case["proposed"]["transformers"][0]
        line = max(case["proposed"]["lines"], key=lambda l: l["loading_percent"])
        ends = {l["id"]: f"{l['from']}–{l['to']}" for l in topo["lines"]}
        extra = [(T["trafo_load"], {"kind": "transformer_loading", "element": trafo["id"], "value": trafo["loading_percent"],
                                    "limit": limits.max_transformer_loading_percent, "unit": "%",
                                    "margin": limits.max_transformer_loading_percent - trafo["loading_percent"]},
                  T["station"].format(kva=_g(topo["station"]["sn_kva"], lang))),
                 (T["cable_load"], {"kind": "line_loading", "element": line["id"], "value": line["loading_percent"],
                                    "limit": limits.max_line_loading_percent, "unit": "%",
                                    "margin": limits.max_line_loading_percent - line["loading_percent"]},
                  f"{line['id']} ({ends.get(line['id'], '')})")]
        where = T["station"].format(kva=_g(topo["station"]["sn_kva"], lang)) if binding["kind"] == "transformer_loading" else \
            f"{binding['element']} ({ends.get(binding['element'], '')})" if binding["kind"] == "line_loading" else binding["element"]
        items = [(T["kinds"][binding["kind"]], binding, where)] + \
                [e for e in extra if (e[1]["kind"], e[1]["element"]) != (binding["kind"], binding["element"])]
        y = heading(f"{T['limiting']} · {T['case'][case['scenario']]}, {T['load'].format(load=round(case['load_multiplier'] * 100))}", y)
        widths = [128, 150, 100, 70, 75]
        head = [cell(h, w, small_b, 1) for h, w in zip((T["quantity"], T["where"], T["value"], T["limit"], T["margin"]), widths)]
        body = [[cell(q, widths[0], small_b if i == 0 else small), cell(w, widths[1]), cell(_value(v, lang, volts.get(v["element"])), widths[2]),
                 cell(_limit(v, lang), widths[3]), cell(_margin(v, lang, T), widths[4])] for i, (q, v, w) in enumerate(items)]
        y = table([head] + body, widths, y) - 12

    # 6 further checks and 7 the measure are measured first: the chart takes the space left
    widths = [276, 72, 70, 105]
    check_rows = []

    def add_check(name, value, limit, holds, level=None):
        level = level or ("none" if holds is None else "fits" if holds else "fail")
        word = {"none": T["failed"], "fits": T["fits"], "check": T["check_word"], "fail": T["fail"]}[level]
        check_rows.append([cell(name, widths[0]), cell(value, widths[1]), cell(limit, widths[2]), _Status(level, word, 7.6)])
    if request.kind == "pv":
        if vc:
            add_check(T["rule3"].format(kw=f"{_g(vc['largest_pv_kw'], lang)} kW"), f"{_n(vc['after']['max_rise_percent'], 2, lang)} %",
                      f"{_n(vc['limit_percent'], 0, lang)} %", vc["holds"])
        else:
            add_check(T["rule3"].format(kw="—"), "—", f"{_n(rules4105.LIMIT_PERCENT, 0, lang)} %", None)
    if phases == 1:
        if ph:
            rule, single = ph["rule"], ph["summary"]["single_phase"]
            add_check(T["rule46"].format(std=rule["standard"]), f"{_n(rule['apparent_power_kva'], 1, lang)} kVA",
                      f"{_n(rule['limit_kva'], 1, lang)} kVA", rule["holds"])
            side, bound = ("lowest", limits.min_voltage_pu) if request.kind == "ev" else ("highest", limits.max_voltage_pu)
            add_check(T["phase_low" if side == "lowest" else "phase_high"].format(phase=single[side]["phase"], bus=single[side]["bus"]),
                      f"{_n(single[side]['vm_pu'], 4, lang)} p.u.", f"{_n(bound, 2, lang)} p.u.", single["within_limits"])
            add_check(T["unbalance"], f"{_n(single['max_unbalance_percent'], 2, lang)} %",
                      f"{_n(rules4105.UNBALANCE_LIMIT_PERCENT, 0, lang)} %", single["unbalance_ok"])
        else:
            add_check(T["rule46"].format(std="VDE-AR-N 4100/4105"), "—", f"{_n(rules4105.SINGLE_PHASE_KVA, 1, lang)} kVA", None)
    if sc:
        fuses = {"feeder_fuse_carries_load": sc["feeder_fuse"], "connection_fuse_trips": sc["connection_fuse"]}
        for k in (k for k in sc["checks"] if k["counts"]):
            fuse = fuses.get(k["key"], {})
            name = T["feeder_fuse"] if k["key"] == "feeder_fuse_carries_load" else T["connection_fuse"] if k["key"] == "connection_fuse_trips" \
                else T["switchgear"] if k["key"] == "switchgear_withstands" else k["title"]
            name = name.format(a=_g(fuse.get("rating_a", 0), lang), assumed=T["assumed"] if fuse.get("assumed") else "",
                               bus=request.bus_id)
            digits = 0 if k["unit"] == "A" else 2
            bound = "≥" if k["key"] == "connection_fuse_trips" else "≤"
            add_check(name, f"{_n(k['value'], digits, lang)} {k['unit']}", f"{bound} {_g(k['limit'], lang) if float(k['limit']).is_integer() else _n(k['limit'], digits, lang)} {k['unit']}", k["holds"],
                      None if k["holds"] or sc["status"] != "check" else "check")
    else:
        add_check(T["short_circuit"], "—", "—", None)
    checks_head = [cell(h, w, small_b, 1) for h, w in zip((T["check"], T["value"], T["limit"], T["result"]), widths)]
    checks_t = Table([checks_head] + check_rows, colWidths=widths)
    sc_note = _p(T["sc_note"][sc["status"]], small_m, width, 2) if sc and sc["status"] != "ok" else None
    checks_h = checks_t.wrap(width, 1e4)[1] + 13 + (sc_note.wrap(width, 1e4)[1] + 2 if sc_note else 0)

    if fix:
        title, why = _fix_text(fix, T, lang, topo)
        measure = [_p(title, _style(9, True), width, 1), _p(why, small, width, 1), _p(T["fixed"].format(hash=fix["hash"]), small_m, width, 1)]
    elif fix is False:
        measure = [_p(T["no_fix"], _style(9, True), width, 2)]
    elif robustness == HOLDS:
        measure = [_p(T["no_measure"], _style(9, True), width, 1), _p(T["no_measure_why"], small_m, width, 1)]
    else:
        measure = [_p(T["no_result"], _style(9, True), width, 2)]
    measure_h = 13 + sum(m.wrap(width, 1e4)[1] for m in measure)

    # 8 footer from the bottom up
    picked = []
    for text in ([next(s["description"] for s in profile["scenarios"] if s["id"] == relevant), profile["limits_note"]] +
                 ([sc["assumptions"][1], next(a for a in sc["assumptions"] if "switchgear" in a)] if sc else []) +
                 ([vc["assumptions"][0]] if vc else []) + ([ph["assumptions"][1]] if ph else []) + [result["limitations"][3]]):
        if text not in picked:
            picked.append(text)
    picked = picked[:6]
    foot = _style(6.8, colour=MUTED, leading=8.4)
    notice = _p(T["notice"], _style(7.2, True, INK, 9), width, 2)
    notes = [_p("• " + text, foot, width, 2) for text in picked]
    bottom = margin
    bottom += put(notice, x0, bottom + notice.wrap(width, 1e4)[1], width) + 5
    for note in reversed(notes):
        bottom += put(note, x0, bottom + note.wrap(width, 1e4)[1], width) + 0.8
    c.setFont(BOLD, 7.2); c.setFillColor(MUTED); c.drawString(x0, bottom + 3, _safe(T["assumptions"]))
    bottom += 13
    c.setStrokeColor(RULE); c.setLineWidth(0.6); c.line(x0, bottom, x0 + width, bottom)
    bottom += 10

    # 5 chart in the space between
    chart_h = min(y - bottom - checks_h - measure_h - 24 - 13, 250)
    if case and chart_h >= 90:
        path, node = [], request.bus_id
        while node is not None:
            path.append(node)
            node = buses[node]["parent"]
        before = {b["id"]: b["vm_pu"] for b in case["baseline"]["buses"]}
        after = {b["id"]: b["vm_pu"] for b in case["proposed"]["buses"]}
        points = [(buses[b]["dist_m"], before[b], after[b]) for b in reversed(path)]
        limit = binding["limit"] if binding["unit"] == "pu" else limits.min_voltage_pu if request.kind == "ev" else limits.max_voltage_pu
        y = heading(T["chart"].format(bus=request.bus_id), y)
        _chart(points, limit, width, chart_h, T, lang).drawOn(c, x0, y - chart_h)
        y -= chart_h + 12

    y = heading(T["checks"], y)
    checks_t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                                  ("BACKGROUND", (0, 0), (-1, 0), PANEL), ("LINEBELOW", (0, 0), (-1, 0), 0.7, MUTED)]))
    y -= put(checks_t, x0, y, width) + 2
    if sc_note:
        y -= put(sc_note, x0, y, width)
    y -= 10

    y = heading(T["measure"], y)
    if fix:
        _shape(c, "fits", x0, y - 9, 8)
    for m in measure:
        y -= put(m, x0 + (12 if fix else 0), y, width - (12 if fix else 0))

    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------
# Area report: one plan (planner.solve) for all requests, as a PDF of one or two pages.

AREA_TEXT = {
    "en": {
        "title": "Area connection plan", "reference": "Reference", "date": "Date", "network": "Network", "policy": "Policy",
        "policies": {"full_power": "Full power", "allow_dimming": "Dimming allowed (§14a EnWG)", "allow_limits": "Dimming and power limits allowed"},
        "summary": "{n} requests, {alone} hold on their own. Joint plan {total}; one by one {one}; saving {saving}.",
        "summary_apart": "{n} requests, {alone} hold on their own. Joint plan {total}; one by one {one}. Not comparable: {why}.",
        "obo_leaves": "one by one leaves {ids} unconnected", "plan_leaves": "this plan leaves {ids} unconnected",
        "plan_rejects": "this plan rejects {ids}, which one by one connects", "does_not_hold": "this plan does not hold",
        "plan_less_power": "this plan delivers less power to {ids} than one by one",
        "plan_more_power": "this plan delivers more power to {ids} than one by one",
        "power_unknown": "the power one by one delivers to each request is not known",
        "joint_fix": "one by one checks each feeder alone and misses what all feeders need together",
        "rejected_head": "Rejected by the planner: {ids}.",
        "rejected": "Rejected", "edited": "This plan was changed by the planner after the solve.", "edited_head": "Note",
        "capped": "Best plan found within the search limit; a cheaper plan may exist.",
        "open_head": "Not every request can be connected. Unresolved: {ids}.",
        "requests": "Requests", "id": "ID", "device": "Device", "point": "Point", "alone": "Alone",
        "decision": "Decision", "kw": "kW", "pays": "Who pays", "share": "Cost share", "status": "Status",
        "ev": "EV charger", "pv": "PV system", "ok": "holds", "fails": "does not hold",
        "payers": {"grid operator": "grid operator", "customer": "customer"},
        "states": {"accepted": "accepted in Plan", "changed": "changed in Plan", "open": "open",
                   "requests": "decided on Requests", "rejected": "rejected"},
        "measures": "Shared grid measures", "measure": "Measure", "serves": "Serves", "cost": "Cost",
        "none": "No grid measure needed.", "total": "Total", "history": "Change history (last {n})",
        "assumptions": "Assumptions", "note": "Note", "at": "Time", "change": "Change",
        "notice": ("Preliminary study on a public benchmark network, not a real grid. Not a binding statement by a grid operator.",
                   "Costs: planning assumption, not an official price."),
        "page": "Page {n}",
    },
    "de": {
        "title": "Anschlussplan für das Gebiet", "reference": "Aktenzeichen", "date": "Datum", "network": "Netz", "policy": "Vorgabe",
        "policies": {"full_power": "Volle Leistung", "allow_dimming": "Steuerung erlaubt (§14a EnWG)",
                     "allow_limits": "Steuerung und Leistungsbegrenzung erlaubt"},
        "summary": "{n} Anfragen, {alone} sind allein zulässig. Gesamtplan {total}; einzeln nacheinander {one}; Ersparnis {saving}.",
        "summary_apart": "{n} Anfragen, {alone} sind allein zulässig. Gesamtplan {total}; einzeln nacheinander {one}. Nicht vergleichbar: {why}.",
        "obo_leaves": "einzeln nacheinander bleiben {ids} ohne Anschluss", "plan_leaves": "dieser Plan lässt {ids} ohne Anschluss",
        "plan_rejects": "dieser Plan lehnt {ids} ab, einzeln nacheinander werden sie angeschlossen",
        "does_not_hold": "dieser Plan ist nicht zulässig",
        "plan_less_power": "dieser Plan liefert {ids} weniger Leistung als einzeln nacheinander",
        "plan_more_power": "dieser Plan liefert {ids} mehr Leistung als einzeln nacheinander",
        "power_unknown": "die Leistung, die einzeln nacheinander jeder Anfrage liefert, ist nicht bekannt",
        "joint_fix": "einzeln nacheinander prüft jeden Abgang für sich und übersieht, was alle Abgänge gemeinsam brauchen",
        "rejected_head": "Vom Planer abgelehnt: {ids}.",
        "rejected": "Abgelehnt", "edited": "Dieser Plan wurde nach der Berechnung vom Planer geändert.", "edited_head": "Hinweis",
        "capped": "Bester innerhalb der Suchgrenze gefundener Plan; ein günstigerer Plan kann existieren.",
        "open_head": "Nicht jede Anfrage lässt sich anschließen. Ungelöst: {ids}.",
        "requests": "Anfragen", "id": "ID", "device": "Anlage", "point": "Anschluss", "alone": "Allein",
        "decision": "Entscheidung", "kw": "kW", "pays": "Kostenträger", "share": "Kostenanteil", "status": "Stand",
        "ev": "Ladeeinrichtung", "pv": "PV-Anlage", "ok": "zulässig", "fails": "nicht zulässig",
        "payers": {"grid operator": "Netzbetreiber", "customer": "Kunde"},
        "states": {"accepted": "im Plan angenommen", "changed": "im Plan geändert", "open": "offen",
                   "requests": "unter Anfragen entschieden", "rejected": "abgelehnt"},
        "measures": "Gemeinsame Netzmaßnahmen", "measure": "Maßnahme", "serves": "Versorgt", "cost": "Kosten",
        "none": "Keine Netzmaßnahme erforderlich.", "total": "Summe", "history": "Änderungsverlauf (letzte {n})",
        "assumptions": "Annahmen (englisch)", "note": "Hinweis (englisch)", "at": "Zeit", "change": "Änderung",
        "notice": ("Vorläufige Untersuchung an einem öffentlichen Benchmark-Netz, kein reales Netz. Keine verbindliche Auskunft eines Netzbetreibers.",
                   "Kosten: Planungsannahme, kein offizieller Preis."),
        "page": "Seite {n}",
    },
}
AREA_STATES = ("open", "requests", "accepted", "changed", "rejected")   # gf-decisions.js state()
AREA_MAX_ROWS = 50


def _area_check(plan, decisions, history):
    """Reject a plan that lacks the keys the report reads; ValueError carries the reason."""
    def need(ok, what):
        if not ok:
            raise ValueError(f"plan: {what}")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    text = lambda v: v is None or isinstance(v, str)          # read as a label key or printed
    ids = lambda v: isinstance(v, list) and all(isinstance(i, str) for i in v)
    need(isinstance(plan, dict), "must be an object")
    for key in ("requests", "measures", "total_eur", "one_by_one", "comparison", "holds", "unresolved", "search"):
        need(key in plan, f"missing key {key}")
    need(isinstance(plan["requests"], list) and 0 < len(plan["requests"]) <= AREA_MAX_ROWS, "requests must be a non-empty list")
    need(isinstance(plan["measures"], list) and len(plan["measures"]) <= AREA_MAX_ROWS, "measures must be a list")
    need(num(plan["total_eur"]), "total_eur must be a number")
    need(isinstance(plan["one_by_one"], dict) and num(plan["one_by_one"].get("total_eur")), "one_by_one.total_eur must be a number")
    comparison = plan["comparison"]
    need(isinstance(comparison, dict) and isinstance(comparison.get("like_for_like"), bool)
         and ids(comparison.get("one_by_one_unresolved")) and ids(comparison.get("joint_unresolved")),
         "comparison needs like_for_like and the unresolved ids of both plans")
    need(isinstance(plan["holds"], bool) and isinstance(plan["unresolved"], list) and isinstance(plan["search"], dict), "holds, unresolved or search has the wrong type")
    saving = plan.get("saving_eur")
    need(saving is None or (num(saving) and abs(saving - (plan["one_by_one"]["total_eur"] - plan["total_eur"])) < 0.01),
         "saving_eur must be one_by_one.total_eur minus total_eur, or null")
    need(all(ids(comparison.get(k, [])) for k in ("plan_rejects", "plan_leaves", "one_by_one_leaves", "plan_less_power", "plan_more_power"))
         and text(comparison.get("reason")), "comparison lists must be ids and reason text")
    need(text(plan.get("policy")) and text(plan.get("network_id")) and text(plan.get("note")), "policy, network_id and note must be text")
    need(plan.get("assumptions") is None or isinstance(plan["assumptions"], list), "assumptions must be a list")
    for r in plan["requests"]:
        need(isinstance(r, dict) and isinstance(r.get("request"), dict) and isinstance(r.get("decision"), dict), "each request needs request and decision")
        need(isinstance(r.get("id"), str) and r["id"], "each request needs an id")
        need(num(r["request"].get("p_kw")) and isinstance(r["request"].get("bus_id"), str), "each request needs bus_id and p_kw")
        need(num(r["decision"].get("delivered_kw")) and num(r.get("cost_share_eur")), "each request needs delivered_kw and cost_share_eur")
        need(text(r["request"].get("kind")) and text(r.get("status_alone")) and text(r.get("status")),
             "kind, status_alone and status must be text")
        need(all(text(r["decision"].get(k)) for k in ("key", "title", "who_pays")), "decision key, title and who_pays must be text")
    for m in plan["measures"]:
        need(isinstance(m, dict) and num(m.get("cost_eur")) and isinstance(m.get("title"), str) and isinstance(m.get("serves"), list),
             "each measure needs title, serves and cost_eur")
    need(decisions is None or isinstance(decisions, dict), "decisions must be an object")
    need(history is None or (isinstance(history, list) and all(isinstance(h, dict) for h in history)), "history must be a list of objects")


def _area_unresolved(plan):
    """Ids the plan leaves without power: the decision does not hold or delivers 0 kW."""
    return [r["id"] for r in plan["requests"]
            if r["decision"].get("key") == "unresolved" or r.get("status") == "fails" or r["decision"]["delivered_kw"] <= 0]


def build_area(plan, decisions=None, history=None, lang="en", reference=None, edited=False):
    """The area report as PDF bytes: requests, decisions, shared grid measures, costs and the total.

    What it shows is worked out from the plan as given, which the planner may have edited after the solve:
    the unresolved requests from the decisions, and a saving only against a one-by-one walk that connects
    the same requests. edited prints a line saying so in place of the solver's note.
    """
    if lang not in AREA_TEXT:
        raise ValueError("lang must be en or de")
    _area_check(plan, decisions, history)
    from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer

    T = AREA_TEXT[lang]
    decisions = decisions or {}
    history = list(history or [])[-10:]
    page_w, page_h = A4
    margin = 36
    width = page_w - 2 * margin

    def eur(x):
        s = f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"
        if lang == "de":
            s = s.replace(",", "\u0001").replace(".", ",").replace("\u0001", ".")
        return f"{s} €"

    small, small_b, small_m = _style(7.6), _style(7.6, True), _style(7.6, colour=MUTED)
    foot = _style(6.8, colour=MUTED, leading=8.4)
    cell = lambda t, s=small: _p(t, s)

    def heading(text):
        return _p(text, _style(9, True, ACCENT))

    def grid(rows, widths, right=()):
        t = Table(rows, colWidths=widths, repeatRows=1)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                 ("TOPPADDING", (0, 0), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE), ("BACKGROUND", (0, 0), (-1, 0), PANEL), ("LINEBELOW", (0, 0), (-1, 0), 0.7, MUTED)]
        t.setStyle(TableStyle(style))
        return t

    capped = bool(plan["search"].get("capped"))
    story = [_p("GRIDFORM Connect", _style(9, True, ACCENT)), Spacer(1, 2), _p(T["title"], _style(19, True)), Spacer(1, 6)]
    meta = [(T["network"], str(plan.get("network_id", "—"))), (T["policy"], T["policies"].get(plan.get("policy"), str(plan.get("policy", "—")))),
            (T["date"], date.today().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d")), (T["reference"], reference or "—")]
    mw = [width * 0.22, width * 0.34, width * 0.14, width * 0.30]
    mt = Table([[cell(k, small_m) for k, _ in meta], [cell(v) for _, v in meta]], colWidths=mw)
    mt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0.6),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEBELOW", (0, 1), (-1, 1), 1.2, ACCENT)]))
    story += [mt, Spacer(1, 6)]
    unresolved = _area_unresolved(plan)
    rejected = [r["id"] for r in plan["requests"] if r["decision"].get("key") == "reject"]
    if [i for i in unresolved if i not in rejected]:
        story += [_p(T["open_head"].format(ids=", ".join(i for i in unresolved if i not in rejected)), _style(9, True, COLOUR["fail"])), Spacer(1, 4)]
    if rejected:
        story += [_p(T["rejected_head"].format(ids=", ".join(rejected)), _style(9, True)), Spacer(1, 4)]
    if capped:
        story += [_p(T["capped"], _style(9, True, COLOUR["check"])), Spacer(1, 4)]
    alone = sum(1 for r in plan["requests"] if r.get("status_alone") == "ok")
    figures = dict(n=len(plan["requests"]), alone=alone, total=eur(plan["total_eur"]), one=eur(plan["one_by_one"]["total_eur"]))
    # The one saving is the plan's own (planner.compare, from the solve or the check of an edited plan): printed only
    # when the plan says it is like for like and both connect the same requests; otherwise the reason instead.
    given, saving = plan["comparison"], plan.get("saving_eur")
    one_open, plan_open = given["one_by_one_unresolved"], set(unresolved)
    if given["like_for_like"] and saving is not None and set(one_open) == plan_open:
        summary = T["summary"].format(saving=eur(saving), **figures)
    else:
        lists = {k: given.get(k) for k in ("plan_rejects", "plan_leaves", "one_by_one_leaves", "plan_less_power", "plan_more_power")}
        if all(v is None for v in lists.values()):   # a plan of planner.solve names only the unresolved ids
            lists = {"plan_rejects": [i for i in rejected if i not in one_open],
                     "plan_leaves": [i for i in unresolved if i not in one_open and i not in rejected],
                     "one_by_one_leaves": [i for i in one_open if i not in plan_open]}
        why = [T[k if k != "one_by_one_leaves" else "obo_leaves"].format(ids=", ".join(v)) for k, v in lists.items() if v]
        if given.get("reason") in ("joint_fix", "does_not_hold", "power_unknown"):
            why = [T[given["reason"]]]
        summary = T["summary_apart"].format(why="; ".join(why) or "—", **figures)
    story += [_p(summary, _style(8.6, leading=11)), Spacer(1, 8), heading(T["requests"]), Spacer(1, 2)]

    w = [60, 80, 54, 42, 85, 24, 66, 64, 48]
    head = [cell(h, small_b) for h in (T["id"], T["device"], T["point"], T["alone"], T["decision"], T["kw"], T["pays"], T["share"], T["status"])]
    body = []
    for r in plan["requests"]:
        req, dec = r["request"], r["decision"]
        state = (decisions.get(r["id"]) or {}).get("status") if isinstance(decisions.get(r["id"]), dict) else None
        state = state if state in AREA_STATES else "open"
        level = {"accepted": "fits", "requests": "fits", "changed": "check", "rejected": "fail", "open": "none"}[state]
        body.append([cell(r["id"], small_b), cell(f"{T.get(req.get('kind'), req.get('kind', '—'))} {_g(req['p_kw'], lang)} kW"),
                     cell(req["bus_id"]), cell(T.get(r.get("status_alone"), "—")),
                     cell(T["rejected"] if dec.get("key") == "reject" else str(dec.get("title", "—"))),
                     cell(_g(dec["delivered_kw"], lang)), cell(T["payers"].get(dec.get("who_pays"), "—")),
                     cell(eur(r["cost_share_eur"])), _Status(level, T["states"][state], 7.6)])
    story += [grid([head] + body, w), Spacer(1, 10), heading(T["measures"]), Spacer(1, 2)]

    if plan["measures"]:
        mw2 = [250, 163, 110]
        mh = [cell(h, small_b) for h in (T["measure"], T["serves"], T["cost"])]
        mb = [[cell(m["title"]), cell(", ".join(str(s) for s in m["serves"]) or "—"), cell(eur(m["cost_eur"]))] for m in plan["measures"]]
        story.append(grid([mh] + mb, mw2))
    else:
        story.append(_p(T["none"], small))
    story += [Spacer(1, 4), _p(f"{T['total']}: {eur(plan['total_eur'])}", _style(10, True)), Spacer(1, 10)]

    if history:
        hw = [92, 70, 361]
        rows = [[cell(str(h.get("at", "—"))), cell(str(h.get("id", "—")), small_b), cell(str(h.get("text", "")))] for h in history]
        story += [KeepTogether([heading(T["history"].format(n=len(history))), Spacer(1, 2), grid([[cell(h, small_b) for h in (T["at"], T["id"], T["change"])]] + rows, hw)]), Spacer(1, 10)]

    assumptions = [a for a in plan.get("assumptions", []) if isinstance(a, str)]
    if assumptions:
        story += [heading(T["assumptions"]), Spacer(1, 2)] + [_p("• " + a, foot) for a in assumptions] + [Spacer(1, 6)]
    if edited:
        story += [heading(T["edited_head"]), Spacer(1, 2), _p(T["edited"], foot)]
    elif isinstance(plan.get("note"), str) and plan["note"]:
        story += [heading(T["note"]), Spacer(1, 2), _p(plan["note"], foot)]

    def page(canvas_, doc):
        canvas_.saveState()
        canvas_.setStrokeColor(RULE); canvas_.setLineWidth(0.6); canvas_.line(margin, margin + 18, margin + width, margin + 18)
        canvas_.setFont(FONT, 6.8); canvas_.setFillColor(MUTED)
        for i, line in enumerate(T["notice"]):
            canvas_.drawString(margin, margin + 6 - 8 * i, _safe(line))
        canvas_.drawRightString(margin + width, margin + 6, _safe(T["page"].format(n=doc.page)))
        canvas_.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin + 30,
                            title=_safe(T["title"]), author="GRIDFORM Connect", pageCompression=1)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


CASE_TEXT = {
    "de": {
        "title": "Netzanschlussstudie · Ladeinfrastruktur", "network": "Netz", "point": "Anschlusspunkt", "date": "Datum",
        "study": "Studie", "reference": "Aktenzeichen", "result": "Ergebnis", "today": "Heute", "future": "Zukünftig",
        "vehicles": "{n} Fahrzeuge", "none": "Keine Variante besteht die Prüfung.", "limit": "Maßgebende Grenze",
        "l_scope": "Stand", "l_element": "Element", "l_value": "Wert / Grenze", "l_margin": "Marge", "baseline": "Ohne Ladung",
        "variants": "Varianten", "option": "Variante", "grid": "Netz", "energy": "Energieziel", "invest": "Investition",
        "decision": "Entscheidung", "chosen": "gewählt", "no_invest": "keine",
        "with": "mit {option}", "chosen_as": "gewählt: {option}", "no_measure": "ohne Maßnahme",
        "rec_ok": "{option} bei {kw} kW ist die günstigste Variante, die in allen untersuchten Fällen die Netzgrenzen einhält und in jedem "
                  "Ankunftsfenster das Energieziel von {kwh} kWh je Fahrzeug erreicht. Investition: {invest}.",
        "rec_none": "Keine Variante erfüllt Netzprüfung und Energieziel zugleich. {items}.", "item_grid": "Netz {word}",
        "item_energy": "Energieziel {word}",
        "options": {"full_power": "Volle Leistung", "managed": "Gesteuertes Laden", "cable": "Parallelkabel",
                    "cable_managed": "Parallelkabel + gesteuertes Laden"},
        "grids": {"within_limits_all_samples": ("fits", "eingehalten"), "mixed_across_samples": ("check", "abhängig von Last"),
                  "violation_all_samples": ("fail", "überschritten"), "indeterminate": ("none", "nicht berechenbar")},
        "met": "erfüllt", "unmet": "nicht erfüllt",
        "kinds": {"voltage_low": "Niedrigste Spannung", "voltage_high": "Höchste Spannung", "line_loading": "Leitungsauslastung",
                  "transformer_loading": "Transformatorauslastung"},
        "margin_word": "Marge", "limit_word": "Grenze", "station": "Ortsnetzstation", "feeder": "Abgang / Leitung",
        "feeder_len": "{m} m", "verify": "Noch zu prüfen", "assumed": "Annahme", "unit_kw": "kW", "unit_kwh": "kWh",
        "fields": {"network_id": "Netz", "bus_id": "Anschlusspunkt", "vehicles": "Fahrzeuge heute", "future_vehicles": "Fahrzeuge zukünftig",
                   "charger_kw": "Ladeleistung je Fahrzeug", "energy_kwh": "Energieziel je Fahrzeug", "hours": "Ladedauer",
                   "windows": "Ankunftsfenster", "managed_kw": "Leistungsgrenze (gesteuert)", "combined_kw": "Leistungsgrenze (Kabel + gesteuert)",
                   "demand_low": "Haushaltslast niedrig", "demand_high": "Haushaltslast hoch", "cable_cost_eur": "Kosten Parallelkabel"},
        "fixed": ("Gleichzeitigkeit und Ankunftszeiten der Fahrzeuge", "Reale Netzdaten des Netzbetreibers", "Schutz und Selektivität vor Ort",
                  "Kostenannahmen (Planungsannahmen, keine Angebote)"),
        "assumptions": "Annahmen der Berechnung (englisch)",
        "notice": "Vorabprüfung, keine Netzanschlusszusage. Kosten sind Planungsannahmen.",
    },
    "en": {
        "title": "Grid connection study · Charging infrastructure", "network": "Network", "point": "Connection point", "date": "Date",
        "study": "Study", "reference": "Reference", "result": "Result", "today": "Today", "future": "Future",
        "vehicles": "{n} vehicles", "none": "No option passes the check.", "limit": "Binding limit",
        "l_scope": "Stage", "l_element": "Element", "l_value": "Value / limit", "l_margin": "Margin", "baseline": "Without charging",
        "variants": "Options", "option": "Option", "grid": "Grid", "energy": "Energy target", "invest": "Investment",
        "decision": "Decision", "chosen": "chosen", "no_invest": "none",
        "with": "with {option}", "chosen_as": "chosen: {option}", "no_measure": "without measure",
        "options": {"full_power": "Full power", "managed": "Managed charging", "cable": "Parallel cable",
                    "cable_managed": "Parallel cable + managed charging"},
        "grids": {"within_limits_all_samples": ("fits", "within limits"), "mixed_across_samples": ("check", "depends on load"),
                  "violation_all_samples": ("fail", "exceeded"), "indeterminate": ("none", "not computable")},
        "met": "met", "unmet": "not met",
        "kinds": {"voltage_low": "Lowest voltage", "voltage_high": "Highest voltage", "line_loading": "Cable loading",
                  "transformer_loading": "Transformer loading"},
        "margin_word": "margin", "limit_word": "limit", "station": "Substation", "feeder": "Feeder / cable",
        "feeder_len": "{m} m", "verify": "Still to verify", "assumed": "Assumed", "unit_kw": "kW", "unit_kwh": "kWh",
        "fields": {"network_id": "Network", "bus_id": "Connection point", "vehicles": "Vehicles today", "future_vehicles": "Vehicles future",
                   "charger_kw": "Charger power per vehicle", "energy_kwh": "Energy target per vehicle", "hours": "Charging time",
                   "windows": "Arrival windows", "managed_kw": "Power cap (managed)", "combined_kw": "Power cap (cable + managed)",
                   "demand_low": "Household load low", "demand_high": "Household load high", "cable_cost_eur": "Parallel cable cost"},
        "fixed": ("Simultaneity and arrival times of the vehicles", "Real grid data from the grid operator", "Protection and selectivity on site",
                  "Cost assumptions (planning assumptions, not quotes)"),
        "assumptions": "Calculation assumptions (as stored)",
        "notice": "Preliminary check, not a grid connection commitment. Costs are planning assumptions.",
    },
}


def _case_binding_target(binding, bus_id):
    """Which diagram element a binding limit belongs to: station, feeder or point."""
    if not binding:
        return None
    kind = binding.get("kind")
    if kind == "transformer_loading":
        return "station"
    if kind == "line_loading":
        return "feeder"
    return "point" if binding.get("element") == bus_id else "feeder"


def _case_diagram(width, height, T, lang, bus_id, dist, binding, tag=None):
    d = Drawing(width, height)
    target = _case_binding_target(binding, bus_id)
    box_w, box_h, y0 = 120, 34, height - 52
    red = COLOUR["fail"]

    def box(x, label, sub, hot):
        d.add(Rect(x, y0, box_w, box_h, rx=3, ry=3, fillColor=PANEL, strokeColor=red if hot else MUTED, strokeWidth=2.2 if hot else 0.8))
        d.add(String(x + box_w / 2, y0 + box_h - 13, _safe(label), fontName=BOLD, fontSize=8, fillColor=INK, textAnchor="middle"))
        d.add(String(x + box_w / 2, y0 + 8, _safe(sub), fontName=FONT, fontSize=7, fillColor=MUTED, textAnchor="middle"))

    right = width - box_w - 4
    box(4, T["station"], "", target == "station")
    box(right, bus_id, T["point"], target == "point")
    hot = target == "feeder"
    mid = y0 + box_h / 2
    d.add(Line(4 + box_w, mid, right, mid, strokeColor=red if hot else ACCENT, strokeWidth=3.4 if hot else 1.6))
    label = T["feeder"] + (" · " + T["feeder_len"].format(m=_n(dist, 0, lang)) if dist is not None else "")
    d.add(String((4 + box_w + right) / 2, mid + 5, _safe(label), fontName=FONT, fontSize=7, fillColor=INK, textAnchor="middle"))
    if binding:
        c = binding
        lines = ((f"{tag}: " if tag else "") + f"{T['kinds'].get(c['kind'], c['kind'])} · {c['element']}",
                 f"{_value(c, lang)} / {T['limit_word']} {_limit(c, lang)}",
                 f"{T['margin_word']} {_case_margin(c, lang)}")
        x, anchor = {"station": (4, "start"), "point": (width - 4, "end")}.get(target, (width / 2, "middle"))
        for i, line in enumerate(lines):
            d.add(String(x, y0 - 13 - 10 * i, _safe(line), fontName=BOLD if i == 0 else FONT, fontSize=7.6,
                         fillColor=red if c["margin"] < 0 else INK, textAnchor=anchor))
    return d


def _case_margin(c, lang):
    sign = "+" if c["margin"] >= 0 else ""
    return f"{sign}{_n(c['margin'], 4, lang)} p.u." if c["unit"] == "pu" else f"{sign}{_n(c['margin'], 1, lang)} %"


def _case_shown_option(stage, chosen):
    """The option a stage's limit row describes: the chosen one, else the recommended one; (row, is_chosen) or (None, False)."""
    options = {o.get("option"): o for o in stage.get("options") or [] if isinstance(o, dict)}
    rec = stage.get("recommendation")
    if chosen in options:
        return options[chosen], True
    if isinstance(rec, dict) and rec.get("option") in options:
        return options[rec["option"]], False
    return None, False


def _case_recommendation_text(rec, stage, T, lang):
    """The recommendation sentence. German is built from the structured fields; English keeps the stored reason."""
    if lang != "de":
        return rec.get("reason") or "—"
    options = [o for o in stage.get("options") or [] if isinstance(o, dict)]
    if rec.get("option"):
        o = next((o for o in options if o.get("option") == rec["option"]), None)
        if o is None or not isinstance(o.get("power_kw"), (int, float)):
            return "—"
        invest = f"{o['investment_eur']:,.0f}".replace(",", ".") + " €" if o.get("investment_eur") else T["no_invest"]
        return T["rec_ok"].format(option=T["options"].get(rec["option"], rec["option"]), kw=_g(o["power_kw"], lang),
                                  kwh=_g(o.get("requested_kwh_per_car", 0), lang), invest=invest)
    items = []
    for o in options:
        parts = []
        status = (o.get("grid") or {}).get("status")
        if status != "within_limits_all_samples":
            parts.append(T["item_grid"].format(word=T["grids"].get(status, ("none", "—"))[1]))
        if o.get("service_met") is False:
            parts.append(T["item_energy"].format(word=T["unmet"]))
        if parts:
            items.append(f"{T['options'].get(o.get('option'), o.get('option'))}: {', '.join(parts)}")
    return T["rec_none"].format(items="; ".join(items) or "—")


def _case_field_value(name, value, T, lang):
    if value is None:
        return "—"
    if name == "windows":
        return ", ".join(f"{w.get('label', '')} {_hm(w.get('arrive'))}–{_hm(w.get('depart'))}" for w in value) or "—"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        unit = {"charger_kw": " kW", "managed_kw": " kW", "combined_kw": " kW", "energy_kwh": " kWh", "hours": " h",
                "cable_cost_eur": " €"}.get(name, "")
        return (f"{value:,.0f}".replace(",", "." if lang == "de" else ",") if name == "cable_cost_eur" else _g(value, lang)) + unit
    return str(value)


def _hm(hour):
    if not isinstance(hour, (int, float)):
        return "—"
    return f"{int(hour):02d}:{int(round((hour % 1) * 60)):02d}"


def build_case(record, lang="de", reference=None):
    """One-page A4 grid connection study for a stored charging-site study. Older results without newer fields print "—"."""
    if lang not in CASE_TEXT:
        raise ValueError("lang must be en or de")
    from reportlab.platypus import SimpleDocTemplate, Spacer

    T = CASE_TEXT[lang]
    result = record.get("result") or {}
    spec = result.get("input") or record.get("input") or {}
    stages = {s.get("stage"): s for s in result.get("stages") or [] if isinstance(s, dict)}
    latest = (record.get("decisions") or {}).get("latest") or {}
    network_id, bus_id = spec.get("network_id"), spec.get("bus_id")
    dist = name = None
    try:
        topo = topology(network_id)
        name = topo.get("name")
        dist = next((b["dist_m"] for b in topo["buses"] if b["id"] == bus_id), None)
    except Exception:
        pass
    page_w, page_h = A4
    margin = 36
    width = page_w - 2 * margin - 12            # the frame keeps 6 pt padding on each side

    def money(x):
        s = f"{x:,.0f}"
        return (s.replace(",", ".") if lang == "de" else s) + " €"

    small, small_b, small_m = _style(7.6), _style(7.6, True), _style(7.6, colour=MUTED)
    cell = lambda t, s=small: _p(t, s)
    heading = lambda t: _p(t, _style(9.5, True, ACCENT))
    box_style = [("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.8),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                 ("BACKGROUND", (0, 0), (-1, 0), PANEL), ("LINEBELOW", (0, 0), (-1, 0), 0.7, MUTED)]

    # binding limits: baseline and, per stage, the chosen or recommended option; the full-power limit only as "without measure"
    def stage_scope(k):
        return f"{T[k]} ({T['vehicles'].format(n=stages[k].get('vehicles', '—'))})" if k in stages else T[k]

    def stage_row(k, label):
        return (stage_scope(k), label)

    limits = [(T["baseline"], (result.get("baseline") or {}).get("binding"), None)]
    for k in ("today", "future"):
        stage = stages.get(k) or {}
        chosen = (latest.get(k) or {}).get("option") if isinstance(latest.get(k), dict) else None
        row, is_chosen = _case_shown_option(stage, chosen)
        full = next((o for o in stage.get("options") or [] if isinstance(o, dict) and o.get("option") == "full_power"), None)
        full_binding = (full or {}).get("binding") or (stage.get("binding") if not row else None)
        if row:
            name = T["options"].get(row["option"], row["option"])
            limits.append((stage_row(k, T["chosen_as" if is_chosen else "with"].format(option=name)), row.get("binding"), None))
            if row["option"] != "full_power" and isinstance(full_binding, dict) and isinstance(full_binding.get("margin"), (int, float)) \
                    and full_binding["margin"] < 0:
                limits.append((stage_row(k, T["no_measure"]), full_binding, "ex"))
        else:
            limits.append((stage_row(k, T["no_measure"]), full_binding, T["no_measure"]))
    shown = [(b, tag) for _, b, tag in limits if isinstance(b, dict) and isinstance(b.get("margin"), (int, float)) and tag != "ex"]
    # p.u. and % margins are on different scales: compare both in percentage points
    tightest, tight_tag = min(shown, key=lambda bt: bt[0]["margin"] * (100 if bt[0].get("unit") == "pu" else 1), default=(None, None))
    limits = [(a, b) for a, b, _ in limits]

    story = [_p("GRIDFORM Connect", _style(9, True, ACCENT)), Spacer(1, 2), _p(T["title"], _style(17, True)), Spacer(1, 6)]
    point = f"{bus_id or '—'}" + (f" · {_n(dist, 0, lang)} m" if dist is not None else "")
    meta = [(T["network"], f"{name or '—'} ({network_id or '—'})"), (T["point"], point),
            (T["date"], date.today().strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d")),
            (T["study"], str(record.get("id") or "—")[:8]), (T["reference"], reference or "—")]
    mt = Table([[cell(k, small_m) for k, _ in meta], [cell(v) for _, v in meta]],
               colWidths=[width * 0.31, width * 0.21, width * 0.12, width * 0.12, width * 0.24])
    mt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 1), (-1, 1), 1.2, ACCENT)]))
    story += [mt, Spacer(1, 8)]

    # Ergebnis
    rows = []
    for key in ("today", "future"):
        rec = (stages.get(key) or {}).get("recommendation")
        head = T[key] + (f" · {T['vehicles'].format(n=stages[key]['vehicles'])}" if key in stages and "vehicles" in stages[key] else "")
        if not isinstance(rec, dict):
            verdict, reason = "—", "—"
        elif rec.get("option"):
            verdict, reason = T["options"].get(rec["option"], rec["option"]), _case_recommendation_text(rec, stages[key], T, lang)
        else:
            verdict, reason = T["none"], _case_recommendation_text(rec, stages[key], T, lang)
        bad = isinstance(rec, dict) and not rec.get("option")
        rows.append([cell(head, small_b), _p(verdict, _style(9, True, COLOUR["fail"] if bad else INK), width * 0.7, 1),
                     _p(reason, small, width * 0.7, 3)])
    inner = Table([[r[0], [r[1], r[2]]] for r in rows], colWidths=[width * 0.22, width * 0.78 - 12])
    inner.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    outer = Table([[[heading(T["result"]), Spacer(1, 2), inner]]], colWidths=[width])
    outer.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LINEBEFORE", (0, 0), (0, -1), 3, ACCENT),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [outer, Spacer(1, 8), _case_diagram(width, 88, T, lang, bus_id or "—", dist, tightest, tight_tag), Spacer(1, 6)]

    # Maßgebende Grenze
    body = []
    for scope, b in limits:
        scope = [cell(scope[0]), cell(scope[1], small_m)] if isinstance(scope, tuple) else cell(scope)
        if isinstance(b, dict) and isinstance(b.get("value"), (int, float)):
            body.append([scope, cell(f"{T['kinds'].get(b.get('kind'), b.get('kind', '—'))} · {b.get('element', '—')}"),
                         cell(f"{_value(b, lang)} / {_limit(b, lang)}"), cell(_case_margin(b, lang), small_b)])
        else:
            body.append([scope, cell("—"), cell("—"), cell("—")])
    lt = Table([[cell(h, small_b) for h in (T["l_scope"], T["l_element"], T["l_value"], T["l_margin"])]] + body,
               colWidths=[width * 0.34, width * 0.28, width * 0.24, width * 0.14])
    lt.setStyle(TableStyle(box_style))
    story += [heading(T["limit"]), Spacer(1, 2), lt, Spacer(1, 8)]

    # Varianten
    story += [heading(T["variants"]), Spacer(1, 2)]
    vw = [width * 0.33, width * 0.22, width * 0.17, width * 0.14, width * 0.14]
    for key in ("today", "future"):
        stage = stages.get(key) or {}
        chosen = (latest.get(key) or {}).get("option") if isinstance(latest.get(key), dict) else None
        head = [cell(f"{T[key]} · {T['vehicles'].format(n=stage.get('vehicles', '—'))}", small_b), cell(T["grid"], small_b),
                cell(T["energy"], small_b), cell(T["invest"], small_b), cell(T["decision"], small_b)]
        body = []
        for o in stage.get("options") or []:
            level, word = T["grids"].get((o.get("grid") or {}).get("status"), ("none", "—"))
            met = o.get("service_met")
            if "investment_eur" not in o:
                inv = "—"
            else:
                inv = money(o["investment_eur"]) if o["investment_eur"] else T["no_invest"]
            body.append([cell(T["options"].get(o.get("option"), str(o.get("option", "—")))),
                         _Status(level, word, 7.6) if word != "—" else cell("—"),
                         _Status("fits" if met else "fail", T["met"] if met else T["unmet"], 7.6) if isinstance(met, bool) else cell("—"),
                         cell(inv), _Status("fits", T["chosen"], 7.6) if chosen and chosen == o.get("option") else cell("")])
        if not body:
            body = [[cell("—")] + [cell("") for _ in range(4)]]
        vt = Table([head] + body, colWidths=vw)
        vt.setStyle(TableStyle(box_style))
        story += [vt, Spacer(1, 5)]

    # Noch zu prüfen
    provenance = result.get("input_provenance") or {}
    assumed = [n for n, v in provenance.items() if v == "assumed" and spec.get(n) is not None]
    items = [f"{T['fields'].get(n, n)}: {_case_field_value(n, spec.get(n), T, lang)}" for n in assumed]
    items = [_p("• " + t + f" ({T['assumed'].lower()})", small, width / 2 - 6, 2) for t in items]
    fixed = [_p("• " + t, small, width - 6, 2) for t in T["fixed"]]
    if items:
        half = (len(items) + 1) // 2
        left, rightcol = items[:half], items[half:] + [""] * (half - len(items[half:]))
        at = Table([[a, b] for a, b in zip(left, rightcol)], colWidths=[width / 2, width / 2])
        at.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.8),
                                ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        items = [at]
    story += [heading(T["verify"]), Spacer(1, 2)] + items + fixed

    def page(canvas_, doc):
        canvas_.saveState()
        canvas_.setStrokeColor(RULE); canvas_.setLineWidth(0.6); canvas_.line(margin + 6, margin + 12, margin + 6 + width, margin + 12)
        canvas_.setFont(FONT, 7.2); canvas_.setFillColor(MUTED)
        canvas_.drawString(margin + 6, margin, _safe(T["notice"]))
        canvas_.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin + 22,
                            title=_safe(T["title"]), author="GRIDFORM Connect", pageCompression=1)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    assert doc.page == 1, "the study must fit on one A4 page"
    return buf.getvalue()
