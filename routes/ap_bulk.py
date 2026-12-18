"""Read-only preview and explicitly approved AP V1-to-V2 recalculation."""
from collections import Counter
from hashlib import sha256
from json import dumps
from secrets import compare_digest, token_urlsafe

from flask import Blueprint, abort, current_app, render_template, request, session
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from models import ApMorphometry, PostopAnalysis, db
from routes.ap_morphometry import METHOD, calculate

ap_bulk_bp = Blueprint("ap_bulk", __name__)
V1 = "AP_LOCAL_V1"

def plan():
    ap_rows = PostopAnalysis.query.filter_by(view_type="AP")
    existing = db.session.query(ApMorphometry.analysis_id).filter_by(method_version=METHOD)
    latest = (db.session.query(func.max(ApMorphometry.id).label("id"))
              .group_by(ApMorphometry.analysis_id).subquery())
    pool = (ap_rows.outerjoin(ApMorphometry, ApMorphometry.analysis_id == PostopAnalysis.id)
            .filter(~PostopAnalysis.id.in_(existing.statement))
            .filter((ApMorphometry.id.is_(None)) | ApMorphometry.id.in_(select(latest.c.id)))
            .add_entity(ApMorphometry).populate_existing().order_by(PostopAnalysis.id))
    counts = Counter(already_v2=ap_rows.filter(PostopAnalysis.id.in_(existing.statement)).count())
    eligible = []
    for image, prior in pool.yield_per(200):
        if not image.display_url or not image.image_width or not image.image_height:
            counts["image"] += 1
            continue
        if prior is None:
            counts["no_review"] += 1
            continue
        if prior.method_version != V1:
            counts["unknown_method"] += 1
            continue
        scale = prior.calibration
        if (not isinstance(scale, dict) or scale.get("verified") is not True
                or scale.get("method") not in ("patient_plane_xy", "two_point")):
            counts["scale"] += 1
            continue
        try:
            output = calculate(dict(confirmed=True, width=image.image_width, height=image.image_height,
                                    points=prior.landmark_data, side=prior.side, timepoint=prior.timepoint,
                                    day=prior.postoperative_day, calibration=scale),
                               image.image_width, image.image_height)
        except (ValueError, TypeError):
            counts["geometry"] += 1
            continue
        output["calibration"].update(origin="bulk_verified_v1", source_revision_id=prior.id)
        eligible.append((image.id, prior.id, output))
    counts["eligible"] = len(eligible)
    return eligible, dict(counts)

def digest(entries):
    return sha256(dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

@ap_bulk_bp.route("/ap-olcum/toplu", methods=["GET","POST"])
def bulk():
    if session.get("role") != "admin":
        abort(403 if session.get("role") else 401)
    csrf = session.setdefault("ap_bulk_csrf", token_urlsafe(32))
    if request.method == "GET":
        return render_template("ap_bulk.html", csrf=csrf)
    if not compare_digest(csrf.encode(), request.form.get("csrf","").encode()):
        abort(403)
    action = request.form.get("action")
    if action not in ("preview","apply"):
        abort(400)
    serializer = URLSafeTimedSerializer(current_app.secret_key, salt="ap-bulk-v2")
    entries, counts = plan()
    payload = [csrf, digest(entries)]
    if action == "preview":
        return render_template("ap_bulk.html", csrf=csrf, counts=counts, receipt=serializer.dumps(payload))
    try:
        unchanged = serializer.loads(request.form.get("receipt",""), max_age=1200) == payload
    except BadData:
        unchanged = False
    if not unchanged or not entries:
        return render_template("ap_bulk.html", csrf=csrf, error="Önizleme değişti veya süresi doldu. Yeniden önizleyin."), 409
    ids = [image_id for image_id, _, _ in entries]
    # Same image-row lock should be taken by other V2 writers before insertion.
    for group in range(0,len(ids),200):
        (PostopAnalysis.query.filter(PostopAnalysis.id.in_(ids[group:group+200]))
         .order_by(PostopAnalysis.id).with_for_update().all())
    refreshed, _ = plan()
    if digest(refreshed) != payload[1]:
        db.session.rollback()
        return render_template("ap_bulk.html", csrf=csrf, error="Kayıtlar değişti. Yeniden önizleyin."), 409
    for image_id, source_id, output in refreshed:
        key = sha256(f"bulk-ap-v2:{image_id}:{source_id}".encode()).hexdigest()
        db.session.add(ApMorphometry(analysis_id=image_id, submission_key=key,
                                     reviewed_by=str(session.get("name", "Admin"))[:100], **output))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return render_template("ap_bulk.html", csrf=csrf, error="Başka bir kayıt işlemi gerçekleşti. Yeniden önizleyin."), 409
    return render_template("ap_bulk.html", csrf=csrf, counts=counts, saved=len(refreshed))

@ap_bulk_bp.after_request
def private(response):
    response.headers["Cache-Control"] = "no-store, private"
    return response
