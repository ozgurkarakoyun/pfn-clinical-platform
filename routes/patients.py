"""
Sadelestirilmis Hasta CRUD endpoint'leri.
- Doktor: sadece kendi olusturdugu hastalari gorebilir
- Admin: tum hastalara erisim
"""
from datetime import datetime
from secrets import compare_digest, token_urlsafe
from pathlib import Path
from flask import Blueprint, request, jsonify, session
from models import db, Patient, ApMorphometry, PostopAnalysis
from sqlalchemy import func, select

UPLOAD_DIR = Path(__file__).parent.parent / 'static' / 'uploads'
VALID_SEX = {'M', 'F'}
VALID_SIDE = {'right', 'left'}
VALID_OUTCOME = {'pending', 'union', 'failure'}


def _parse_patient_payload(data, *, partial=False):
    """Hasta verisini doğrula ve normalize et. Hatalarda (None, mesaj) döner."""
    cleaned = {}

    if not partial or 'age' in data:
        if data.get('age') is None or data.get('age') == '':
            return None, 'Yas zorunlu'
        try:
            age = int(data.get('age'))
        except (TypeError, ValueError):
            return None, 'Yas sayisal olmali'
        if age < 0 or age > 120:
            return None, 'Yas 0-120 arasinda olmali'
        cleaned['age'] = age

    if not partial or 'sex' in data:
        sex = data.get('sex')
        if not sex:
            return None, 'Cinsiyet zorunlu'
        if sex not in VALID_SEX:
            return None, 'Cinsiyet M veya F olmali'
        cleaned['sex'] = sex

    if not partial or 'side' in data:
        side = data.get('side')
        if not side:
            return None, 'Taraf zorunlu'
        if side not in VALID_SIDE:
            return None, 'Taraf right veya left olmali'
        cleaned['side'] = side

    if 'outcome' in data or not partial:
        outcome = data.get('outcome', 'pending') or 'pending'
        if outcome not in VALID_OUTCOME:
            return None, 'Outcome pending, union veya failure olmali'
        cleaned['outcome'] = outcome

    if 'nail_brand' in data or not partial:
        nail_brand = data.get('nail_brand')
        cleaned['nail_brand'] = nail_brand.strip() if isinstance(nail_brand, str) and nail_brand.strip() else None

    if 'outcome_notes' in data or not partial:
        outcome_notes = data.get('outcome_notes')
        cleaned['outcome_notes'] = outcome_notes.strip() if isinstance(outcome_notes, str) and outcome_notes.strip() else None

    return cleaned, None


def _delete_patient_uploads(patient):
    """Hasta silinirken ilişkili yüklenmiş görüntü dosyalarını da temizle."""
    filenames = []
    if patient.preop_analysis and patient.preop_analysis.image_filename:
        filenames.append(patient.preop_analysis.image_filename)
    for analysis in patient.postop_analyses.all():
        if analysis.image_filename:
            filenames.append(analysis.image_filename)

    for filename in filenames:
        path = UPLOAD_DIR / filename
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass

patients_bp = Blueprint('patients', __name__, url_prefix='/api/patients')


def require_doctor_or_admin():
    """Decorator alternatifi: 401 don eger yetki yoksa"""
    if session.get('role') not in ('doctor', 'admin'):
        return jsonify({'error': 'Giris yapmalisiniz'}), 401
    return None


def require_admin():
    if session.get('role') != 'admin':
        return jsonify({'error': 'Admin yetkisi gerekli'}), 403
    return None


@patients_bp.route('', methods=['POST'])
def create_patient():
    """
    Yeni hasta kaydi (doktor veya admin).
    Doktor: session'a created_patients listesine eklenir.
    """
    auth = require_doctor_or_admin()
    if auth:
        return auth
    
    try:
        data = request.get_json() or {}
        
        cleaned, error = _parse_patient_payload(data, partial=False)
        if error:
            return jsonify({'error': error}), 400
        
        patient = Patient(
            age=cleaned['age'],
            sex=cleaned['sex'],
            side=cleaned['side'],
            nail_brand=cleaned.get('nail_brand'),
            outcome=cleaned.get('outcome', 'pending'),
            outcome_notes=cleaned.get('outcome_notes'),
            created_by=session.get('name', 'Unknown'),
        )
        
        db.session.add(patient)
        db.session.commit()
        
        # Doktor session'ina kaydet (sonradan erisebilsin)
        if session.get('role') == 'doctor':
            created = session.get('created_patients', [])
            if patient.id not in created:
                created.append(patient.id)
                session['created_patients'] = created
                session.modified = True
        
        return jsonify({
            'success': True,
            'patient': patient.to_dict(detailed=True),
        }), 201
        
    except Exception as e:
        db.session.rollback()
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@patients_bp.route('', methods=['GET'])
def list_patients():
    """
    Hasta listesi - SADECE ADMIN.
    Doktor listeyi goremez.
    """
    auth = require_admin()
    if auth:
        return auth
    
    try:
        page = int(request.args.get('page', 1))
        per_page = min(int(request.args.get('per_page', 50)), 200)
        side_filter = request.args.get('side')
        sex_filter = request.args.get('sex')
        outcome_filter = request.args.get('outcome')
        nail_filter = request.args.get('nail_brand')
        
        query = Patient.query
        
        if side_filter:
            query = query.filter_by(side=side_filter)
        if sex_filter:
            query = query.filter_by(sex=sex_filter)
        if outcome_filter:
            query = query.filter_by(outcome=outcome_filter)
        if nail_filter:
            query = query.filter_by(nail_brand=nail_filter)
        
        query = query.order_by(Patient.created_at.desc())
        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        
        return jsonify({
            'success': True,
            'patients': [p.to_dict(detailed=True) for p in pagination.items],
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': pagination.total,
                'pages': pagination.pages,
            }
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/<int:patient_id>', methods=['GET'])
def get_patient(patient_id):
    """
    Hasta detay.
    Doktor: sadece kendi olusturdugu hastayi (session check)
    Admin: tum hastalar
    """
    auth = require_doctor_or_admin()
    if auth:
        return auth
    
    # Doktor session check
    if session.get('role') == 'doctor':
        created = session.get('created_patients', [])
        if patient_id not in created:
            return jsonify({'error': 'Bu hastaya erisim yetkiniz yok'}), 403
    
    try:
        patient = Patient.query.get_or_404(patient_id)
        
        data = patient.to_dict(detailed=True)
        data['preop_analysis'] = patient.preop_analysis.to_dict() if patient.preop_analysis else None
        analyses = patient.postop_analyses.order_by(None).order_by(PostopAnalysis.id).all()
        data['postop_analyses'] = [p.to_dict() for p in analyses]
        ap_ids = [a.id for a in analyses if a.view_type == 'AP']
        if ap_ids:
            from routes.ap_morphometry import METHOD
            newest_ids = (select(func.max(ApMorphometry.id))
                .where(ApMorphometry.analysis_id.in_(ap_ids), ApMorphometry.method_version == METHOD,
                       ApMorphometry.femoral_offset_mm.is_not(None),
                       ApMorphometry.femoral_neck_length_mm.is_not(None))
                .group_by(ApMorphometry.analysis_id))
            summaries = {r.analysis_id: {
                'femoral_offset_mm': r.femoral_offset_mm,
                'femoral_neck_length_mm': r.femoral_neck_length_mm,
            } for r in ApMorphometry.query.filter(ApMorphometry.id.in_(newest_ids))}
            for a in data['postop_analyses']:
                if a['id'] in summaries:
                    a['ap_morphometry'] = summaries[a['id']]
        
        result = {'success': True, 'patient': data}
        if session.get('role') == 'admin':
            if 'demographics_csrf' not in session:
                session['demographics_csrf'] = token_urlsafe(32)
            result['demographics_csrf'] = session['demographics_csrf']
        response = jsonify(result)
        response.headers['Cache-Control'] = 'no-store'
        return response
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/<int:patient_id>/neighbors', methods=['GET'])
def patient_neighbors(patient_id):
    """
    Onceki/sonraki hasta ID'leri (ID artan sirada) + duzeltme durumlari.
    Admin: tum hastalar arasinda; Doktor: sadece kendi olusturdugu hastalar arasinda.
    Doner: {prev_id, next_id, position, total, current_corrected, prev_corrected, next_corrected}
    """
    auth = require_doctor_or_admin()
    if auth:
        return auth
    
    def _is_corrected(pid):
        """Bir hastanin duzeltilip duzeltilmedigini hizli sorgula."""
        if pid is None:
            return False
        from models import PreopAnalysis, PostopAnalysis
        preop_c = PreopAnalysis.query.filter_by(
            patient_id=pid, manual_corrected=True
        ).first() is not None
        if preop_c:
            return True
        return PostopAnalysis.query.filter_by(
            patient_id=pid, keypoints_manual_corrected=True
        ).first() is not None
    
    try:
        if session.get('role') == 'doctor':
            created = sorted(session.get('created_patients', []))
            if patient_id not in created:
                return jsonify({'error': 'Bu hastaya erisim yetkiniz yok'}), 403
            idx = created.index(patient_id)
            prev_id = created[idx - 1] if idx > 0 else None
            next_id = created[idx + 1] if idx < len(created) - 1 else None
            position = idx + 1
            total = len(created)
        else:
            total = Patient.query.count()
            position = Patient.query.filter(Patient.id <= patient_id).count()
            prev_p = Patient.query.filter(Patient.id < patient_id).order_by(Patient.id.desc()).first()
            next_p = Patient.query.filter(Patient.id > patient_id).order_by(Patient.id.asc()).first()
            prev_id = prev_p.id if prev_p else None
            next_id = next_p.id if next_p else None
        
        return jsonify({
            'success': True,
            'prev_id': prev_id,
            'next_id': next_id,
            'position': position,
            'total': total,
            'current_corrected': _is_corrected(patient_id),
            'prev_corrected': _is_corrected(prev_id),
            'next_corrected': _is_corrected(next_id),
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/jump/<int:patient_id>', methods=['GET'])
def patient_jump(patient_id):
    """
    Vaka numarasi yazip git: ID'nin gecerli olup olmadigini kontrol et.
    Doktor: sadece kendi olusturdugu hastalara.
    Doner: {exists: bool, accessible: bool}
    """
    auth = require_doctor_or_admin()
    if auth:
        return auth
    
    try:
        patient = Patient.query.get(patient_id)
        if not patient:
            return jsonify({'success': True, 'exists': False, 'accessible': False})
        
        if session.get('role') == 'doctor':
            created = session.get('created_patients', [])
            if patient_id not in created:
                return jsonify({'success': True, 'exists': True, 'accessible': False})
        
        return jsonify({'success': True, 'exists': True, 'accessible': True})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/<int:patient_id>', methods=['PUT'])
def update_patient(patient_id):
    """
    Hasta guncelle - sonuc (outcome) eklemek icin.
    Doktor sadece kendi olusturdugu hastayi guncelleyebilir.
    """
    auth = require_doctor_or_admin()
    if auth:
        return auth
    
    if session.get('role') == 'doctor':
        created = session.get('created_patients', [])
        if patient_id not in created:
            return jsonify({'error': 'Bu hastayi guncelleyemezsiniz'}), 403
    
    try:
        patient = Patient.query.get_or_404(patient_id)
        data = request.get_json() or {}
        
        if not isinstance(data, dict):
            return jsonify({'error': 'Geçersiz hasta verisi.'}), 400
        if 'age' in data or 'sex' in data:
            if session.get('role') != 'admin':
                return jsonify({'error': 'Yaş ve cinsiyet düzeltmesi için yönetici yetkisi gerekli.'}), 403
            csrf = session.get('demographics_csrf')
            supplied_csrf = request.headers.get('X-Demographics-CSRF', '')
            if not csrf or not supplied_csrf.isascii() or not compare_digest(csrf, supplied_csrf):
                return jsonify({'error': 'Oturum doğrulanamadı. Sayfayı yenileyin.'}), 403
            if 'age' in data and (type(data['age']) is not int or not 0 <= data['age'] <= 120):
                return jsonify({'error': 'Yaş 0 ile 120 arasında tam sayı olmalı.'}), 400
            if 'sex' in data and (not isinstance(data['sex'], str) or data['sex'] not in VALID_SEX):
                return jsonify({'error': 'Cinsiyet seçimi geçersiz.'}), 400
            original = data.get('previous_demographics')
            if not isinstance(original, dict):
                return jsonify({'error': 'İlk değerler eksik. Sayfayı yenileyin.'}), 400
            patient = db.session.execute(
                db.select(Patient).where(Patient.id == patient_id).with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one()
            if original.get('age') != patient.age or original.get('sex') != patient.sex:
                return jsonify({'error': 'Yaş veya cinsiyet başka bir oturumda değişti. Sayfayı yenileyin.'}), 409

        allowed_fields = {'age', 'sex', 'side', 'nail_brand', 'outcome', 'outcome_notes'}
        cleaned, error = _parse_patient_payload(
            {k: v for k, v in data.items() if k in allowed_fields},
            partial=True,
        )
        if error:
            return jsonify({'error': error}), 400

        for field, value in cleaned.items():
            setattr(patient, field, value)
        
        db.session.commit()
        return jsonify({'success': True, 'patient': patient.to_dict(detailed=True)})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/<int:patient_id>', methods=['DELETE'])
def delete_patient(patient_id):
    """Hastayi sil - SADECE ADMIN."""
    auth = require_admin()
    if auth:
        return auth
    
    try:
        patient = Patient.query.get_or_404(patient_id)
        _delete_patient_uploads(patient)
        db.session.delete(patient)
        db.session.commit()
        return jsonify({'success': True, 'message': f'Hasta #{patient_id} silindi'})
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/stats', methods=['GET'])
def patient_stats():
    """Genel istatistikler - SADECE ADMIN."""
    auth = require_admin()
    if auth:
        return auth
    
    try:
        from sqlalchemy import func
        
        total = Patient.query.count()
        male = Patient.query.filter_by(sex='M').count()
        female = Patient.query.filter_by(sex='F').count()
        right = Patient.query.filter_by(side='right').count()
        left = Patient.query.filter_by(side='left').count()
        
        # Outcome dagilimi
        union = Patient.query.filter_by(outcome='union').count()
        failure = Patient.query.filter_by(outcome='failure').count()
        pending = Patient.query.filter(
            (Patient.outcome == 'pending') | (Patient.outcome == None)
        ).count()
        
        # Yas
        age_stats = db.session.query(
            func.avg(Patient.age),
            func.min(Patient.age),
            func.max(Patient.age),
        ).first()
        
        # Civi markasi dagilimi
        nail_dist = db.session.query(
            Patient.nail_brand, func.count(Patient.id)
        ).group_by(Patient.nail_brand).all()
        
        return jsonify({
            'success': True,
            'total': total,
            'sex': {'male': male, 'female': female},
            'side': {'right': right, 'left': left},
            'outcome': {
                'union': union,
                'failure': failure,
                'pending': pending,
                'failure_rate': failure / max(total, 1),
            },
            'age': {
                'mean': float(age_stats[0]) if age_stats[0] else None,
                'min': age_stats[1],
                'max': age_stats[2],
            },
            'nail_brands': [
                {'brand': brand or 'Belirsiz', 'count': count}
                for brand, count in nail_dist
            ],
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/export-csv', methods=['GET'])
def export_csv():
    """Tum verileri CSV olarak indir - SADECE ADMIN."""
    auth = require_admin()
    if auth:
        return auth
    
    try:
        import csv
        import io
        from flask import Response
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Header
        writer.writerow([
            'patient_id', 'age', 'sex', 'side', 'nail_brand', 'outcome',
            'preop_ao_class', 'preop_confidence',
            'postop_ap_tad', 'postop_ap_nsa', 'postop_ap_cleveland', 'postop_ap_parker_ap',
            'postop_ap_risk_score', 'postop_ap_risk_category',
            'postop_lat_tad', 'has_lat',
            'created_by', 'created_at'
        ])
        
        for p in Patient.query.order_by(Patient.id).all():
            preop = p.preop_analysis
            postop_ap_list = p.postop_analyses.filter_by(view_type='AP').all()
            postop_lat_list = p.postop_analyses.filter_by(view_type='LAT').all()
            
            ap = postop_ap_list[0] if postop_ap_list else None
            lat = postop_lat_list[0] if postop_lat_list else None
            
            writer.writerow([
                p.id, p.age, p.sex, p.side, p.nail_brand or '', p.outcome or 'pending',
                (preop.final_class if preop else ''),
                (preop.ai_confidence if preop else ''),
                (ap.tad_ap_mm if ap else ''),
                (ap.nsa_deg if ap else ''),
                (ap.cleveland_zone if ap else ''),
                (ap.parker_ap_ratio if ap else ''),
                (ap.risk_score if ap else ''),
                (ap.risk_category if ap else ''),
                (lat.tad_lat_mm if lat else ''),
                ('yes' if lat else 'no'),
                p.created_by or '',
                p.created_at.isoformat() if p.created_at else '',
            ])
        
        csv_data = output.getvalue()
        output.close()
        
        return Response(
            csv_data,
            mimetype='text/csv',
            headers={'Content-Disposition': 'attachment; filename=pfn_data.csv'}
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@patients_bp.route('/export-xlsx', methods=['GET'])
def export_xlsx():
    """
    Tum verileri Excel (.xlsx) olarak indir - SADECE ADMIN.
    3 sayfa:
      1) Hasta Verileri: row-per-patient, tum olcumler
      2) Cleveland Dagilimi: AP ve frogleg (LAT) cleveland zonlarinin dagilimi
      3) Istatistikler: TAD-AP, TAD frogleg, TAD toplam, NSA, Parker AP/ML icin
         tanimsal istatistikler (n, ortalama, SS, medyan, min, max, IQR)
         + outcome bazli alt gruplama (kaynama / failure / belirsiz)
    """
    auth = require_admin()
    if auth:
        return auth
    
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        from flask import Response
        from datetime import datetime as _dt
        from sqlalchemy import func
        from models import PostopAnalysis
        import io
        import statistics
        
        wb = Workbook()
        
        # Ortak stiller
        header_font = Font(bold=True, color='FFFFFF', size=11)
        header_fill = PatternFill('solid', fgColor='1E40AF')
        header_align = Alignment(horizontal='center', vertical='center', wrap_text=True)
        thin = Side(border_style='thin', color='CBD5E1')
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        light_fill = PatternFill('solid', fgColor='F8FAFC')
        
        # ========== SAYFA 1: Hasta Verileri ==========
        ws1 = wb.active
        ws1.title = 'Hasta Verileri'
        
        headers = [
            'Hasta ID', 'Yas', 'Cinsiyet', 'Taraf', 'Civi Markasi', 'Sonuc',
            'AO Sinif (Preop)', 'AO Confidence', 'AO Manuel Duz.',
            'TAD-AP (mm)', 'TAD Frogleg/LAT (mm)', 'TAD Toplam (Baumgaertner, mm)',
            'calTAD-AP (Kuzyk, mm)', 'calTAD Toplam (mm)',
            'NSA (derece)',
            'Cleveland AP (S/C/I)', 'Cleveland LAT (P/C/A)', 'Cleveland Zone 1-9',
            'Parker AP Oran (eski-bozuk)', 'Parker ML Oran (eski-bozuk)',
            'Parker AP S-I (0=inf, 1=sup)', 'Parker AP M-L (0=lat, 1=med)',
            'Parker LAT A-P (0=ant, 1=post)',
            'Risk Skoru', 'Risk Kategori',
            'Keypoint Duz.',
            'Olusturan Doktor', 'Olusturma Tarihi'
        ]
        
        ws1.append(headers)
        for cell in ws1[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        ws1.row_dimensions[1].height = 38
        
        sex_map = {'M': 'Erkek', 'F': 'Kadin'}
        side_map = {'right': 'Sag', 'left': 'Sol'}
        outcome_map = {'union': 'Kaynama', 'failure': 'Failure (cut-out)', 'pending': 'Belirsiz'}
        
        # Istatistik icin numeric kolonlari topla
        stat_data = {
            'Yas': [],
            'TAD-AP (mm)': [],
            'TAD Frogleg/LAT (mm)': [],
            'TAD Toplam (mm)': [],
            'calTAD-AP (mm)': [],
            'calTAD Toplam (mm)': [],
            'NSA (derece)': [],
            'Parker AP (eski-bozuk)': [],
            'Parker ML (eski-bozuk)': [],
            'Parker AP S-I (duzeltilmis, 0=inf 1=sup)': [],
            'Parker AP M-L (duzeltilmis, 0=lat 1=med)': [],
            'Parker LAT A-P (duzeltilmis, 0=ant 1=post)': [],
        }
        stat_by_outcome = {}  # {outcome: {metric: [...]}}
        
        def _safe_round(v, ndigits):
            if v is None:
                return ''
            try:
                return round(float(v), ndigits)
            except (TypeError, ValueError):
                return ''
        
        for p in Patient.query.order_by(Patient.id).all():
            preop = p.preop_analysis
            ap = (p.postop_analyses
                    .filter_by(view_type='AP')
                    .order_by(PostopAnalysis.created_at.desc())
                    .first())
            lat = (p.postop_analyses
                    .filter_by(view_type='LAT')
                    .order_by(PostopAnalysis.created_at.desc())
                    .first())
            
            tad_ap = ap.tad_ap_mm if ap else None
            tad_lat = lat.tad_lat_mm if lat else None
            tad_total = (tad_ap + tad_lat) if (tad_ap is not None and tad_lat is not None) else None
            
            # calTAD (Kuzyk)
            cal_ap = ap.caltad_ap_mm if ap else None
            cal_total = (cal_ap + tad_lat) if (cal_ap is not None and tad_lat is not None) else None
            
            # Duzeltme isaretleri
            preop_corrected_flag = 'Evet' if (preop and preop.manual_corrected) else ''
            kp_corrected_flag = ''
            if ap and ap.keypoints_manual_corrected:
                kp_corrected_flag = 'AP'
            if lat and lat.keypoints_manual_corrected:
                kp_corrected_flag = (kp_corrected_flag + (', ' if kp_corrected_flag else '') + 'LAT')
            
            # Cleveland 1-9 birlestirilmis zon hesabi (sadece AP+LAT birlikte varsa)
            cleveland_zone_number = ''
            ap_zone_clean = ap.cleveland_zone if ap else None
            lat_zone_clean = lat.cleveland_zone if lat else None
            if ap_zone_clean and lat_zone_clean:
                try:
                    from ai.geometrik_modul import combine_cleveland_zones
                    cz = combine_cleveland_zones(ap_zone_clean, lat_zone_clean)
                    if cz['zone_number']:
                        cleveland_zone_number = f"Zone {cz['zone_number']}"
                except Exception:
                    cleveland_zone_number = ''
            
            row = [
                p.id,
                p.age,
                sex_map.get(p.sex, p.sex),
                side_map.get(p.side, p.side),
                p.nail_brand or '',
                outcome_map.get(p.outcome or 'pending', p.outcome or 'pending'),
                (preop.final_class if preop else ''),
                _safe_round(preop.ai_confidence, 3) if preop else '',
                preop_corrected_flag,
                _safe_round(tad_ap, 2),
                _safe_round(tad_lat, 2),
                _safe_round(tad_total, 2),
                _safe_round(cal_ap, 2),
                _safe_round(cal_total, 2),
                _safe_round(ap.nsa_deg, 1) if ap else '',
                (ap_zone_clean or ''),
                (lat_zone_clean or ''),
                cleveland_zone_number,
                _safe_round(ap.parker_ap_ratio, 3) if ap else '',
                _safe_round(ap.parker_ml_ratio, 3) if ap else '',
                _safe_round(ap.parker_si_corrected, 3) if ap else '',
                _safe_round(ap.parker_ml_corrected, 3) if ap else '',
                _safe_round(lat.parker_si_corrected, 3) if lat else '',
                (ap.risk_score if ap else ''),
                (ap.risk_category if ap else ''),
                kp_corrected_flag,
                p.created_by or '',
                p.created_at.strftime('%Y-%m-%d') if p.created_at else '',
            ]
            ws1.append(row)
            
            # Stat topla
            outc = p.outcome or 'pending'
            if outc not in stat_by_outcome:
                stat_by_outcome[outc] = {k: [] for k in stat_data.keys()}
            
            if p.age is not None:
                stat_data['Yas'].append(p.age)
                stat_by_outcome[outc]['Yas'].append(p.age)
            if tad_ap is not None:
                stat_data['TAD-AP (mm)'].append(tad_ap)
                stat_by_outcome[outc]['TAD-AP (mm)'].append(tad_ap)
            if tad_lat is not None:
                stat_data['TAD Frogleg/LAT (mm)'].append(tad_lat)
                stat_by_outcome[outc]['TAD Frogleg/LAT (mm)'].append(tad_lat)
            if tad_total is not None:
                stat_data['TAD Toplam (mm)'].append(tad_total)
                stat_by_outcome[outc]['TAD Toplam (mm)'].append(tad_total)
            if cal_ap is not None:
                stat_data['calTAD-AP (mm)'].append(cal_ap)
                stat_by_outcome[outc]['calTAD-AP (mm)'].append(cal_ap)
            if cal_total is not None:
                stat_data['calTAD Toplam (mm)'].append(cal_total)
                stat_by_outcome[outc]['calTAD Toplam (mm)'].append(cal_total)
            if ap and ap.nsa_deg is not None:
                stat_data['NSA (derece)'].append(ap.nsa_deg)
                stat_by_outcome[outc]['NSA (derece)'].append(ap.nsa_deg)
            if ap and ap.parker_ap_ratio is not None:
                stat_data['Parker AP (eski-bozuk)'].append(ap.parker_ap_ratio)
                stat_by_outcome[outc]['Parker AP (eski-bozuk)'].append(ap.parker_ap_ratio)
            if ap and ap.parker_ml_ratio is not None:
                stat_data['Parker ML (eski-bozuk)'].append(ap.parker_ml_ratio)
                stat_by_outcome[outc]['Parker ML (eski-bozuk)'].append(ap.parker_ml_ratio)
            if ap and ap.parker_si_corrected is not None:
                stat_data['Parker AP S-I (duzeltilmis, 0=inf 1=sup)'].append(ap.parker_si_corrected)
                stat_by_outcome[outc]['Parker AP S-I (duzeltilmis, 0=inf 1=sup)'].append(ap.parker_si_corrected)
            if ap and ap.parker_ml_corrected is not None:
                stat_data['Parker AP M-L (duzeltilmis, 0=lat 1=med)'].append(ap.parker_ml_corrected)
                stat_by_outcome[outc]['Parker AP M-L (duzeltilmis, 0=lat 1=med)'].append(ap.parker_ml_corrected)
            # LAT'ta Parker S-I (vertikal eksen LAT'ta anterior-posterior yonu)
            # LAT'ta Parker ML kolonu kaldirildi (anlamsizdi)
            if lat and lat.parker_si_corrected is not None:
                stat_data['Parker LAT A-P (duzeltilmis, 0=ant 1=post)'].append(lat.parker_si_corrected)
                stat_by_outcome[outc]['Parker LAT A-P (duzeltilmis, 0=ant 1=post)'].append(lat.parker_si_corrected)
        
        # Kolon genislikleri (Hasta Verileri sayfasi) - 28 kolon
        # ID Yas Cins Taraf Civi Sonuc AO_Sin Conf AO_Duz TAD_AP TAD_LAT TAD_Top calTAD_AP calTAD_Top NSA Cleve_AP Cleve_LAT Zone1-9 P_AP_eski P_ML_eski P_A_AP P_B_AP P_LAT_AP Risk Risk_Kat KP_Duz Doktor Tarih
        col_widths = [9, 6, 9, 7, 14, 18, 13, 11, 12, 12, 18, 22, 16, 18, 11, 14, 14, 14, 14, 14, 13, 13, 18, 10, 13, 13, 16, 14]
        for i, w in enumerate(col_widths, 1):
            ws1.column_dimensions[get_column_letter(i)].width = w
        
        # Veri satirlarina border + zebra
        for row_idx in range(2, ws1.max_row + 1):
            for col_idx in range(1, len(headers) + 1):
                cell = ws1.cell(row=row_idx, column=col_idx)
                cell.border = border
                if row_idx % 2 == 0:
                    cell.fill = light_fill
        
        ws1.freeze_panes = 'B2'
        
        # ========== SAYFA 2: Cleveland Dagilimi ==========
        ws2 = wb.create_sheet('Cleveland Dagilimi')
        ws2['A1'] = 'Cleveland Zon Dagilimi'
        ws2['A1'].font = Font(bold=True, size=14, color='1E40AF')
        ws2['A2'] = ('AP grafi: superior/central/inferior (3 sinif).  '
                     'LAT grafi: anterior/central/posterior (3 sinif).  '
                     'AP+LAT birlikte = Zone 1-9.')
        ws2['A2'].font = Font(italic=True, color='64748B', size=10)
        ws2.row_dimensions[2].height = 28
        ws2['A2'].alignment = Alignment(wrap_text=True, vertical='top')
        
        # ---- AP grafi dagilimi (S/C/I) ----
        ws2.append([])
        ws2.append(['AP Grafi - Superior/Central/Inferior dagilimi'])
        ws2.cell(row=ws2.max_row, column=1).font = Font(bold=True, size=12, color='1E40AF')
        
        cleveland_ap_raw = (db.session.query(
                              PostopAnalysis.cleveland_zone, func.count(PostopAnalysis.id))
                           .filter_by(view_type='AP')
                           .group_by(PostopAnalysis.cleveland_zone).all())
        ap_dict_raw = {(z or 'Belirsiz'): c for z, c in cleveland_ap_raw}
        ap_total = sum(ap_dict_raw.values()) or 1
        
        ws2.append(['Zon (AP)', 'n', '%'])
        hdr_row_ap = ws2.max_row
        for cell in ws2[hdr_row_ap]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        
        for zone_key in ['superior', 'central', 'inferior', 'Belirsiz']:
            if zone_key in ap_dict_raw:
                n = ap_dict_raw[zone_key]
                ws2.append([zone_key, n, f'{(n / ap_total * 100):.1f}%'])
        # bilinmeyen formattaki eski kayitlar
        for zone_key, n in ap_dict_raw.items():
            if zone_key not in ['superior', 'central', 'inferior', 'Belirsiz']:
                ws2.append([zone_key, n, f'{(n / ap_total * 100):.1f}%'])
        ws2.append(['TOPLAM', sum(ap_dict_raw.values()), '100.0%' if ap_dict_raw else '-'])
        total_row_ap = ws2.max_row
        for cell in ws2[total_row_ap]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='E0E7FF')
        
        for row_idx in range(hdr_row_ap + 1, ws2.max_row + 1):
            for col_idx in range(1, 4):
                ws2.cell(row=row_idx, column=col_idx).border = border
        
        # ---- LAT grafi dagilimi (P/C/A) ----
        ws2.append([])
        ws2.append([])
        ws2.append(['LAT Grafi - Anterior/Central/Posterior dagilimi'])
        ws2.cell(row=ws2.max_row, column=1).font = Font(bold=True, size=12, color='1E40AF')
        
        cleveland_lat_raw = (db.session.query(
                                PostopAnalysis.cleveland_zone, func.count(PostopAnalysis.id))
                            .filter_by(view_type='LAT')
                            .group_by(PostopAnalysis.cleveland_zone).all())
        lat_dict_raw = {(z or 'Belirsiz'): c for z, c in cleveland_lat_raw}
        lat_total = sum(lat_dict_raw.values()) or 1
        
        ws2.append(['Zon (LAT)', 'n', '%'])
        hdr_row_lat = ws2.max_row
        for cell in ws2[hdr_row_lat]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        
        for zone_key in ['anterior', 'central', 'posterior', 'Belirsiz']:
            if zone_key in lat_dict_raw:
                n = lat_dict_raw[zone_key]
                ws2.append([zone_key, n, f'{(n / lat_total * 100):.1f}%'])
        for zone_key, n in lat_dict_raw.items():
            if zone_key not in ['anterior', 'central', 'posterior', 'Belirsiz']:
                ws2.append([zone_key, n, f'{(n / lat_total * 100):.1f}%'])
        ws2.append(['TOPLAM', sum(lat_dict_raw.values()), '100.0%' if lat_dict_raw else '-'])
        total_row_lat = ws2.max_row
        for cell in ws2[total_row_lat]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='E0E7FF')
        
        for row_idx in range(hdr_row_lat + 1, ws2.max_row + 1):
            for col_idx in range(1, 4):
                ws2.cell(row=row_idx, column=col_idx).border = border
        
        # ---- Birlestirilmis Zone 1-9 dagilimi ----
        ws2.append([])
        ws2.append([])
        ws2.append(['Cleveland Zone 1-9 Dagilimi (AP + LAT birlikte mevcut olan hastalar)'])
        ws2.cell(row=ws2.max_row, column=1).font = Font(bold=True, size=12, color='1E40AF')
        ws2.append(['Zone 5 = central-central (ideal). Zone 8 = inferior-central (en guvenli). Zone 1-3 = superior (cut-out riski).'])
        ws2.cell(row=ws2.max_row, column=1).font = Font(italic=True, color='64748B', size=10)
        
        # Vaka basina Zone 1-9 sayimi
        from ai.geometrik_modul import combine_cleveland_zones as _combine_cz
        zone_9_counter = {i: 0 for i in range(1, 10)}
        zone_9_labels = {
            1: 'Superior - Posterior', 2: 'Superior - Central', 3: 'Superior - Anterior',
            4: 'Central - Posterior', 5: 'Central - Central (IDEAL)', 6: 'Central - Anterior',
            7: 'Inferior - Posterior', 8: 'Inferior - Central (GUVENLI)', 9: 'Inferior - Anterior',
        }
        combined_total = 0
        for p in Patient.query.all():
            ap_ = p.postop_analyses.filter_by(view_type='AP').first()
            lat_ = p.postop_analyses.filter_by(view_type='LAT').first()
            if ap_ and lat_ and ap_.cleveland_zone and lat_.cleveland_zone:
                cz = _combine_cz(ap_.cleveland_zone, lat_.cleveland_zone)
                if cz['zone_number']:
                    zone_9_counter[cz['zone_number']] += 1
                    combined_total += 1
        
        ws2.append(['Zone', 'Aciklama', 'n', '%'])
        hdr_row_z9 = ws2.max_row
        for cell in ws2[hdr_row_z9]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        
        denom = combined_total or 1
        for zn in range(1, 10):
            n = zone_9_counter[zn]
            ws2.append([
                f'Zone {zn}', zone_9_labels[zn], n,
                f'{(n / denom * 100):.1f}%' if combined_total else '-',
            ])
        ws2.append(['TOPLAM', '', combined_total, '100.0%' if combined_total else '-'])
        total_row_z9 = ws2.max_row
        for cell in ws2[total_row_z9]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='E0E7FF')
        
        for row_idx in range(hdr_row_z9 + 1, ws2.max_row + 1):
            for col_idx in range(1, 5):
                ws2.cell(row=row_idx, column=col_idx).border = border
        
        for col_letter, w in [('A', 24), ('B', 32), ('C', 10), ('D', 10), ('E', 10)]:
            ws2.column_dimensions[col_letter].width = w
        
        # ============ Sag/sol kalca dagilimi (Cleveland AP icin - keypoint kontrolu) ============
        ws2.append([])
        ws2.append([])
        ws2.append(['SAG vs SOL KALCA - Cleveland AP Dagilimi (taraf-konvansiyon kontrolu)'])
        side_title_row = ws2.max_row
        ws2.cell(row=side_title_row, column=1).font = Font(bold=True, size=12, color='1E40AF')
        ws2.append(['Sag ve sol kalca arasinda S/C/I dagilimi simetrikse keypoint isaretleme dogru calisiyor demektir'])
        ws2.cell(row=ws2.max_row, column=1).font = Font(italic=True, color='64748B', size=10)
        
        from models import Patient as _Patient
        cleveland_right = (db.session.query(
                              PostopAnalysis.cleveland_zone, func.count(PostopAnalysis.id))
                          .join(_Patient, PostopAnalysis.patient_id == _Patient.id)
                          .filter(PostopAnalysis.view_type == 'AP', _Patient.side == 'right')
                          .group_by(PostopAnalysis.cleveland_zone).all())
        cleveland_left = (db.session.query(
                             PostopAnalysis.cleveland_zone, func.count(PostopAnalysis.id))
                         .join(_Patient, PostopAnalysis.patient_id == _Patient.id)
                         .filter(PostopAnalysis.view_type == 'AP', _Patient.side == 'left')
                         .group_by(PostopAnalysis.cleveland_zone).all())
        
        right_dict = {(z or 'Belirsiz'): c for z, c in cleveland_right}
        left_dict = {(z or 'Belirsiz'): c for z, c in cleveland_left}
        right_total = sum(right_dict.values()) or 1
        left_total = sum(left_dict.values()) or 1
        
        ws2.append([])
        ws2.append(['Zon (AP)', 'Sag Kalca (n)', 'Sag (%)', 'Sol Kalca (n)', 'Sol (%)'])
        side_hdr_row = ws2.max_row
        for cell in ws2[side_hdr_row]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        
        side_zones = ['superior', 'central', 'inferior']
        for zone in side_zones:
            r_n = right_dict.get(zone, 0)
            l_n = left_dict.get(zone, 0)
            ws2.append([
                zone, r_n,
                f'{(r_n / right_total * 100):.1f}%' if right_total else '0.0%',
                l_n,
                f'{(l_n / left_total * 100):.1f}%' if left_total else '0.0%',
            ])
        # bilinmeyen formattaki kayitlar
        for zone in list(right_dict.keys()) + list(left_dict.keys()):
            if zone not in side_zones and zone not in [r[0] for r in ws2.iter_rows(min_row=side_hdr_row+1, values_only=True) if r[0]]:
                r_n = right_dict.get(zone, 0)
                l_n = left_dict.get(zone, 0)
                ws2.append([
                    zone, r_n,
                    f'{(r_n / right_total * 100):.1f}%' if right_total else '0.0%',
                    l_n,
                    f'{(l_n / left_total * 100):.1f}%' if left_total else '0.0%',
                ])
        ws2.append([
            'TOPLAM',
            sum(right_dict.values()),
            '100.0%' if right_dict else '-',
            sum(left_dict.values()),
            '100.0%' if left_dict else '-',
        ])
        side_total_row = ws2.max_row
        for cell in ws2[side_total_row]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill('solid', fgColor='E0E7FF')
        
        for row_idx in range(side_hdr_row + 1, ws2.max_row + 1):
            for col_idx in range(1, 6):
                ws2.cell(row=row_idx, column=col_idx).border = border
        
        # ========== SAYFA 3: Istatistikler ==========
        ws3 = wb.create_sheet('Istatistikler')
        ws3['A1'] = 'Tanimsal Istatistikler'
        ws3['A1'].font = Font(bold=True, size=14, color='1E40AF')
        ws3['A2'] = 'TAD-AP, TAD frogleg, TAD toplam (Baumgaertner), NSA, Parker AP/ML olcumlerinin dagilimi'
        ws3['A2'].font = Font(italic=True, color='64748B', size=11)
        
        ws3.append([])
        ws3.append([
            'Olcum', 'n', 'Ortalama', 'Std Sapma',
            'Medyan', 'Min', 'Max', 'IQR (Q1 - Q3)'
        ])
        hdr_row3 = ws3.max_row
        for cell in ws3[hdr_row3]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = border
        ws3.row_dimensions[hdr_row3].height = 32
        
        def descstat(values):
            """Tanimsal istatistik. Bos liste icin '-' doner."""
            if not values:
                return ['-', '-', '-', '-', '-', '-', '-']
            n = len(values)
            mean = sum(values) / n
            try:
                sd = statistics.stdev(values) if n > 1 else 0.0
            except statistics.StatisticsError:
                sd = 0.0
            med = statistics.median(values)
            mn = min(values)
            mx = max(values)
            # IQR (sade Tukey hinge)
            if n >= 4:
                sorted_v = sorted(values)
                lower = sorted_v[:n // 2]
                upper = sorted_v[(n + 1) // 2:]
                q1 = statistics.median(lower)
                q3 = statistics.median(upper)
                iqr_str = f'{q1:.2f} - {q3:.2f}'
            else:
                iqr_str = '-'
            return [n, round(mean, 2), round(sd, 2), round(med, 2),
                    round(mn, 2), round(mx, 2), iqr_str]
        
        # Genel istatistikler
        ws3.append(['--- TUM HASTALAR ---'])
        ws3.cell(row=ws3.max_row, column=1).font = Font(bold=True, size=12, color='065F46')
        ws3.cell(row=ws3.max_row, column=1).fill = PatternFill('solid', fgColor='D1FAE5')
        
        for label in stat_data.keys():
            ws3.append([label] + descstat(stat_data[label]))
        
        # Outcome bazli
        ws3.append([])
        ws3.append(['--- SONUC BAZINDA ALT GRUPLAR ---'])
        ws3.cell(row=ws3.max_row, column=1).font = Font(bold=True, size=12, color='1E40AF')
        ws3.cell(row=ws3.max_row, column=1).fill = PatternFill('solid', fgColor='DBEAFE')
        
        for outc, outc_label in [
            ('union', 'Kaynama (Union)'),
            ('failure', 'Failure (Cut-out)'),
            ('pending', 'Belirsiz / Pending'),
        ]:
            if outc not in stat_by_outcome:
                continue
            ws3.append([])
            ws3.append([f'>>> {outc_label} (n={len(stat_by_outcome[outc].get("Yas", []))})'])
            ws3.cell(row=ws3.max_row, column=1).font = Font(bold=True, color='92400E')
            ws3.cell(row=ws3.max_row, column=1).fill = PatternFill('solid', fgColor='FEF3C7')
            
            for metric in stat_data.keys():
                ws3.append([metric] + descstat(stat_by_outcome[outc].get(metric, [])))
        
        # Tum satirlara border (header sonrasi)
        for row_idx in range(hdr_row3, ws3.max_row + 1):
            for col_idx in range(1, 9):
                ws3.cell(row=row_idx, column=col_idx).border = border
        
        for col_letter, w in [
            ('A', 28), ('B', 8), ('C', 12), ('D', 12),
            ('E', 11), ('F', 9), ('G', 9), ('H', 16)
        ]:
            ws3.column_dimensions[col_letter].width = w
        
        ws3.freeze_panes = 'A4'
        
        # ===== Kaydet =====
        out = io.BytesIO()
        wb.save(out)
        out.seek(0)
        
        filename = f'pfn_klinik_veri_{_dt.now().strftime("%Y%m%d")}.xlsx'
        return Response(
            out.read(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={'Content-Disposition': f'attachment; filename={filename}'}
        )
        
    except ImportError as e:
        return jsonify({
            'error': 'openpyxl kutuphanesi yuklenmemis. requirements.txt icine "openpyxl==3.1.2" ekleyip yeniden deploy edin.',
            'detail': str(e),
        }), 500
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
