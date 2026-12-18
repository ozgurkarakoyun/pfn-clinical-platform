"""Reviewed AP morphology, independent from the original PFN metrics."""
from math import acos, degrees, hypot, isfinite
import hashlib
import json

from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from secrets import compare_digest, token_urlsafe

from flask import Blueprint, abort, current_app, jsonify, redirect, request, session, url_for
from models import ApMorphometry, PostopAnalysis, db

ap_morphometry_bp = Blueprint("ap_morphometry", __name__)
METHOD = "AP_AXIS_INTERSECTION_V2"
POINTS = ("head_center", "neck_distal", "shaft_proximal", "shaft_distal")


def number(value, name, minimum=1e-8, maximum=1e6):
    if isinstance(value, bool):
        raise ValueError(name)
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        raise ValueError(name) from None
    if not isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(name)
    return value


def point(value, width, height):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("İşaret noktası eksik.")
    return [number(value[0], "Geçersiz yatay nokta.", 0, width - 1),
            number(value[1], "Geçersiz dikey nokta.", 0, height - 1)]


def geometry(points, scale=(1, 1)):
    h, n, p, d = [[v[0]*scale[0], v[1]*scale[1]] for v in points]
    u = (n[0]-h[0], n[1]-h[1])
    v = (d[0]-p[0], d[1]-p[1])
    length, shaft = hypot(*u), hypot(*v)
    if min(length, shaft) <= 1e-8:
        raise ValueError("Boyun ve şaft noktaları ayrı olmalıdır.")
    cos = (u[0]*v[0]+u[1]*v[1]) / (length*shaft)
    angle = degrees(acos(min(1, max(-1, cos))))
    angle = 180-angle if angle < 90 else angle
    offset = abs(v[0]*(h[1]-p[1])-v[1]*(h[0]-p[0])) / shaft
    return angle, offset, length


def shaft_neck_intersection(points, width, height):
    h, n, p, d = points
    ux, uy = n[0] - h[0], n[1] - h[1]
    vx, vy = d[0] - p[0], d[1] - p[1]
    neck, shaft = hypot(ux, uy), hypot(vx, vy)
    if min(neck, shaft) < 1:
        raise ValueError("Boyun ve şaft eksenleri için ayrı noktalar işaretleyin.")
    cross = ux*vy - uy*vx
    if abs(cross)/(neck*shaft) < 0.0871557427:  # 5°; destabilizing extrapolation
        raise ValueError("Eksenler paralel veya birbirine çok yakın; noktaları düzeltin.")
    wx, wy = p[0] - h[0], p[1] - h[1]
    t = (wx*vy - wy*vx) / cross
    s = (wx*uy - wy*ux) / cross
    if t < 1-1e-8:
        raise ValueError("Kesişim boyun referansından sonra olmalı. Referansı baş ile şaft arasındaki boyun eksenine yerleştirin.")
    if s > 1e-8:
        raise ValueError("Kesişim şaftın proksimal uzantısında olmalı. Proksimal ve distal şaft noktalarını kontrol edin.")
    if t > 6 or s < -8:
        raise ValueError("Kesişim işaretlenen eksenlerden çok uzak; anatomik noktaları düzeltin.")
    x, y = h[0] + t*ux, h[1] + t*uy
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError("Kesişim grafi dışında; anatomik noktaları veya grafiyi kontrol edin.")
    return [x, y]


def calculate(payload, width, height):
    if not isinstance(payload, dict) or payload.get("confirmed") is not True:
        raise ValueError("AP görüntüyü, tarafı ve anatomik noktaları doğrulayın.")
    if width is None or height is None:
        raise ValueError("Kayıtlı görüntü boyutu bulunamadı.")
    if payload.get("width") != width or payload.get("height") != height:
        raise ValueError("Ekrandaki görüntü, kaydın orijinal boyutlarıyla uyuşmuyor.")
    supplied = payload.get("points")
    if not isinstance(supplied, dict):
        raise ValueError("Anatomik noktalar eksik.")
    points = {name: point(supplied.get(name), width, height) for name in POINTS}
    marks = list(points.values())
    raw, _, _ = geometry(marks)
    intersection = shaft_neck_intersection(marks, width, height)
    points["neck_shaft_intersection"] = intersection
    side, timepoint = payload.get("side"), payload.get("timepoint")
    if side not in ("left", "right") or timepoint not in ("early_postop", "followup", "unknown"):
        raise ValueError("Taraf ve zaman noktası belirtilmeli.")
    day = payload.get("day")
    if day not in ("", None):
        day = number(day, "Ameliyat sonrası gün geçersiz.", 0, 7300)
        if day != int(day):
            raise ValueError("Ameliyat sonrası gün tam sayı olmalı.")
        day = int(day)
    else:
        day = None
    c = payload.get("calibration")
    if not isinstance(c, dict) or c.get("method") not in ("none", "two_point", "patient_plane_xy"):
        raise ValueError("Kalibrasyon yöntemi geçersiz.")
    method = c["method"]
    calibration = {"method": method}
    scaled = offset = length = None
    if method != "none":
        if c.get("verified") is not True:
            raise ValueError("Kalibrasyon kaynağını ve ölçüm düzlemini doğrulayın.")
        if method == "two_point":
            a, b = point(c.get("a"), width, height), point(c.get("b"), width, height)
            db_px = hypot(b[0]-a[0], b[1]-a[1])
            if db_px < 1:
                raise ValueError("Kalibrasyon noktaları ayrı olmalıdır.")
            mm = number(c.get("reference_mm"), "Referans uzunluğu geçersiz.", 0.01, 1000)
            x = y = mm / db_px
            calibration.update({"a": a, "b": b, "reference_mm": mm})
        else:
            x = number(c.get("spacing_x"), "Hasta düzlemi X ölçeği geçersiz.", 0.001, 10)
            y = number(c.get("spacing_y"), "Hasta düzlemi Y ölçeği geçersiz.", 0.001, 10)
        calibration.update({"spacing_x": x, "spacing_y": y, "verified": True})
        scaled, offset, _ = geometry(marks, (x, y))
        head = points["head_center"]
        length = hypot((intersection[0]-head[0])*x, (intersection[1]-head[1])*y)
    return dict(method_version=METHOD, side=side, timepoint=timepoint, postoperative_day=day,
                landmark_data=points, calibration=calibration, nsa_site_deg=raw,
                nsa_scaled_qc_deg=scaled, femoral_offset_mm=offset, femoral_neck_length_mm=length)


def can_review_patient(patient_id):
    role = session.get("role")
    return role == "admin" or (
        role == "doctor" and patient_id in session.get("created_patients", [])
    )


def inline_context(analysis):
    if not can_review_patient(analysis.patient_id) or analysis.view_type != "AP" or not analysis.display_url:
        return None
    csrf = session.setdefault("ap_morphometry_csrf", token_urlsafe(32))
    history = (ApMorphometry.query.filter_by(analysis_id=analysis.id)
               .order_by(ApMorphometry.id.desc()).limit(30).all())
    latest = None
    if history:
        x = history[0]
        latest = {name: getattr(x, name) for name in (
            "method_version", "side", "timepoint", "postoperative_day", "landmark_data", "calibration",
            "nsa_site_deg", "nsa_scaled_qc_deg", "femoral_offset_mm", "femoral_neck_length_mm")}
    return dict(analysis=analysis, csrf=csrf, history=history, latest=latest)


@ap_morphometry_bp.route("/ap-olcum/<int:analysis_id>", methods=["GET", "POST"])
def measure(analysis_id):
    role = session.get("role")
    if role not in ("admin", "doctor"):
        abort(403 if role else 401)
    query = PostopAnalysis.query.filter_by(id=analysis_id)
    if role == "doctor":
        # Match the existing patient-detail/implant scope. Do not expose
        # whether an analysis id belongs to a different doctor's record.
        query = query.filter(PostopAnalysis.patient_id.in_(session.get("created_patients", [])))
    analysis = query.first_or_404()
    if analysis.view_type != "AP" or not analysis.display_url:
        abort(422)
    if request.method == "GET":
        return redirect(url_for("postop_analyzer", analysis_id=analysis_id))
    csrf = session.get("ap_morphometry_csrf")
    sent = request.headers.get("X-AP-CSRF", "")
    if not csrf or not compare_digest(csrf.encode(), sent.encode()):
        abort(403)
    data = request.get_json(silent=True)
    if isinstance(data, dict) and data.get("action") == "save":
        # Match the bulk writer's row lock ordering; a new manual revision wins normally.
        analysis = query.populate_existing().with_for_update().first_or_404()
        if analysis.view_type != "AP" or not analysis.display_url:
            abort(422)
    try:
        result = calculate(data, analysis.image_width, analysis.image_height)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    serializer = URLSafeTimedSerializer(current_app.secret_key, salt="ap-morphometry-preview-v1")
    digest = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    confirmation = [analysis_id, csrf, digest]
    if data.get("action") == "save":
        try:
            receipt = data.get("receipt")
            verified = serializer.loads(receipt, max_age=1800) if isinstance(receipt, str) else None
        except (BadSignature, TypeError, ValueError):
            verified = None
        if not isinstance(verified, list) or len(verified) != 4 or verified[:3] != confirmation:
            return jsonify(error="Kaydetmeden önce güncel ölçümü yeniden önizleyin."), 400
        sid = hashlib.sha256(receipt.encode()).hexdigest()
        row = ApMorphometry(analysis_id=analysis.id, submission_key=sid,
                            reviewed_by=str(session.get("name", "Admin"))[:100], **result)
        db.session.add(row)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            row = ApMorphometry.query.filter_by(submission_key=sid, analysis_id=analysis.id).one_or_none()
            if row is None:
                return jsonify(error="Ölçüm kaydedilemedi."), 409
        result["revision_id"] = row.id
    elif data.get("action") == "preview":
        result["receipt"] = serializer.dumps(confirmation + [token_urlsafe(12)])
    else:
        return jsonify(error="İşlem geçersiz."), 400
    return jsonify(result)


@ap_morphometry_bp.after_request
def do_not_cache(response):
    response.headers["Cache-Control"] = "no-store, private"
    return response
