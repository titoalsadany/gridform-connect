"""One-page PDF of a single connection request, the sheet a planner files with it.

Every number is recalculated here: the verdict and limiting values by engine.assess, the further
checks by rules4105 and shortcircuit, the measure by fixes.fixes_for. Status is a shape plus a word.
"""
import io
import math
from datetime import date

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, PolyLine, String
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

VERDICT = {"within_limits_all_samples": "Fits", "mixed_across_samples": "Check: depends on household load",
           "violation_all_samples": "Does not fit", "indeterminate": "Calculation failed"}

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
