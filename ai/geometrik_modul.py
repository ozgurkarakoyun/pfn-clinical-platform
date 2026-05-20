"""
PFN AP/LAT grafisinden klinik parametre hesabı.
- Baumgaertner TAD: APEX = anatomic_neck_axis extension
- NSA, Cleveland, Parker AP (vida-femur eksen kesisimi)
"""
import numpy as np
import math


def euclidean_distance(p1, p2):
    return np.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)


def calculate_line_angle(line_a, line_b):
    v1 = np.array([line_a[1][0] - line_a[0][0], line_a[1][1] - line_a[0][1]], dtype=float)
    v2 = np.array([line_b[1][0] - line_b[0][0], line_b[1][1] - line_b[0][1]], dtype=float)
    n1 = np.linalg.norm(v1)
    n2 = np.linalg.norm(v2)
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0
    cos_angle = np.dot(v1, v2) / (n1 * n2)
    cos_angle = np.clip(cos_angle, -1.0, 1.0)
    angle = math.degrees(math.acos(cos_angle))
    return angle if angle <= 180 else 360 - angle


def line_line_intersection(p1, p2, p3, p4):
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-9:
        return None
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    x = x1 + t * (x2 - x1)
    y = y1 + t * (y2 - y1)
    return (float(x), float(y))


def compute_femur_head_geometry(keypoints):
    center = np.array(keypoints['head_center'])
    d_vertical = euclidean_distance(keypoints['head_superior'], keypoints['head_inferior'])
    d_horizontal = euclidean_distance(keypoints['head_medial'], keypoints['head_lateral'])
    diameter_pixel = (d_vertical + d_horizontal) / 2
    radius = diameter_pixel / 2
    return center, radius, diameter_pixel


def compute_apex_baumgaertner(keypoints):
    """APEX = head_center + radius * (head_center - neck_distal) / |...|"""
    screw_tip = np.array(keypoints['screw_tip'])
    head_center = np.array(keypoints['head_center'])
    neck_distal = np.array(keypoints['neck_distal'])
    
    center, radius, diameter_pixel = compute_femur_head_geometry(keypoints)
    
    neck_axis = head_center - neck_distal
    axis_length = np.linalg.norm(neck_axis)
    
    if axis_length < 1e-6:
        x_ap = float(np.linalg.norm(screw_tip - head_center))
        return (float(head_center[0]), float(head_center[1])), x_ap, diameter_pixel, 'fallback_center'
    
    axis_unit = neck_axis / axis_length
    apex = head_center + radius * axis_unit
    x_ap_pixel = float(np.linalg.norm(screw_tip - apex))
    
    return (float(apex[0]), float(apex[1])), x_ap_pixel, diameter_pixel, 'anatomic_neck_axis'


def compute_apex_caltad(keypoints):
    """
    calTAD referans noktasi (Kuzyk 2012, kalkar-tabanli TAD).
    
    Geometri:
      - Boyun ekseni yonu u = (HC - ND) / |HC - ND|
      - Kalkar hatti: HI noktasindan gecen, u'ya PARALEL cizgi
      - calTAD ref = bu kalkar hattinin femur basi cemberini (HI disinda) terk ettigi nokta
    
    HI cember uzerinde oldugu icin denklem sadelesir:
      Cember: |P - HC|^2 = R^2
      P = HI + t*u  uzerinde
      => |HI - HC|^2 + 2t*(HI-HC).u + t^2 = R^2
      |HI - HC| ≈ R oldugu icin sabit terim R^2'ye yakindir, t=0 (HI) bir kok
      => t = -2 * ((HI - HC) . u)  diger kokun degeri (uzak kesisim)
    
    Geri donus: (cal_ref_point, screw_tip_to_calref_pixel_mesafesi, diameter_pixel, method)
    """
    screw_tip = np.array(keypoints['screw_tip'])
    head_center = np.array(keypoints['head_center'])
    head_inferior = np.array(keypoints['head_inferior'])
    neck_distal = np.array(keypoints['neck_distal'])
    
    _, _, diameter_pixel = compute_femur_head_geometry(keypoints)
    
    neck_axis = head_center - neck_distal
    axis_length = np.linalg.norm(neck_axis)
    
    if axis_length < 1e-6:
        # Fallback: HI kendisini kullan
        x_cal = float(np.linalg.norm(screw_tip - head_inferior))
        return (float(head_inferior[0]), float(head_inferior[1])), x_cal, diameter_pixel, 'fallback_HI'
    
    u = neck_axis / axis_length
    
    # HI - HC vektoru; ust formulun direkt uygulanmasi
    hi_minus_hc = head_inferior - head_center
    t = -2.0 * float(np.dot(hi_minus_hc, u))
    cal_ref = head_inferior + t * u
    
    x_cal_pixel = float(np.linalg.norm(screw_tip - cal_ref))
    
    return (float(cal_ref[0]), float(cal_ref[1])), x_cal_pixel, diameter_pixel, 'calcar_parallel'


def compute_parker_ratios(keypoints, view_type='AP'):
    """
    Parker ratio (Parker 1992 orijinal tanim).
    
    Vidanin femur basi icindeki ORTA NOKTASI uzerinden hesaplanir, vida cikis noktasi degil.
    Vida merkezi: vida ekseninin baz icinden gecen iki kesisim noktasinin tam ortasi.
    Geometrik ozellik: bu nokta her zaman head_center'in vida ekseni uzerine projeksiyonudur
    (chord perpendicular bisector property).
    
    AP grafide:
      Parker_SI = (HI_y - center_y) / (HI_y - HS_y)
        0 = inferior, 1 = superior, 0.5 = central
        Yuksek deger = cut-out riski yuksek (superior pozisyon)
      Parker_ML = (center_x - HL_x) / (HM_x - HL_x)
        0 = lateral, 1 = medial, 0.5 = central
    
    LAT grafide:
      Parker_SI: AP ile ayni (vertikal konum)
      Parker_ML: horizontal eksen LAT'ta anterior-posterior yonune denk gelir
        Konvansiyon: head_lateral genelde posterior, head_medial anterior tarafa karsilik gelir
        0 = posterior, 1 = anterior (klinik konvansiyon)
    
    Geri donus: dict {
        'parker_si': float,
        'parker_ml': float,
        'screw_center': [x, y],  # vida merkezi koordinatlari
    }
    Hata durumunda tum alanlar None.
    """
    try:
        screw_tip = np.array(keypoints['screw_tip'], dtype=float)
        neck_distal = np.array(keypoints['neck_distal'], dtype=float)
        head_center = np.array(keypoints['head_center'], dtype=float)
        head_sup = np.array(keypoints['head_superior'], dtype=float)
        head_inf = np.array(keypoints['head_inferior'], dtype=float)
        head_med = np.array(keypoints['head_medial'], dtype=float)
        head_lat = np.array(keypoints['head_lateral'], dtype=float)
    except (KeyError, TypeError, ValueError):
        return {'parker_si': None, 'parker_ml': None, 'screw_center': None}
    
    # Vida ekseni yonu (ND -> ST, sonra ileriye uzanir)
    screw_axis = screw_tip - neck_distal
    axis_len = np.linalg.norm(screw_axis)
    if axis_len < 1e-6:
        return {'parker_si': None, 'parker_ml': None, 'screw_center': None}
    d = screw_axis / axis_len
    
    # VIDA MERKEZI = head_center'in vida ekseni uzerine projeksiyonu
    # Bu nokta her zaman vida ekseninin baz cemberi icinden gectigi iki noktanin tam ortasidir
    # (chord midpoint = circle_center'in chord uzerine projeksiyonu)
    t_proj = float(np.dot(head_center - neck_distal, d))
    screw_center = neck_distal + t_proj * d
    
    # Parker SI (superior-inferior): inferior'dan ölç, 0=inf, 1=sup (Parker 1992 tanim)
    sup_y, inf_y = head_sup[1], head_inf[1]
    if abs(inf_y - sup_y) > 1e-3:
        # (HI_y - center_y) / (HI_y - HS_y)
        # center_y = HI_y ise oran 0 (inferior)
        # center_y = HS_y ise oran 1 (superior)
        parker_si = (inf_y - screw_center[1]) / (inf_y - sup_y)
        parker_si = max(0.0, min(1.0, parker_si))
    else:
        parker_si = 0.5
    
    # Parker ML (medial-lateral): lateral'dan ölç, 0=lat, 1=med
    # Hem sag hem sol kalca icin dogru calisir cunku hem pay hem payda ayni sign'i tasir
    lat_x, med_x = head_lat[0], head_med[0]
    if abs(med_x - lat_x) > 1e-3:
        parker_ml = (screw_center[0] - lat_x) / (med_x - lat_x)
        parker_ml = max(0.0, min(1.0, parker_ml))
    else:
        parker_ml = 0.5
    
    return {
        'parker_si': float(round(parker_si, 4)),
        'parker_ml': float(round(parker_ml, 4)),
        'screw_center': [
            float(round(screw_center[0], 2)),
            float(round(screw_center[1], 2))
        ],
    }


def compute_pfn_parameters(keypoints, pixel_spacing_mm=0.14, D_true_mm=45.0, manual_apex=None, view_type='AP'):
    """
    PFN grafisinden klinik parametreler.
    view_type: 'AP' (anteroposterior) veya 'LAT' (lateral)
    
    AP grafi:
      - TAD-AP (Baumgaertner)
      - NSA (neck-shaft angle)
      - Cleveland zone (9-bolge): superior/central/inferior x lateral/central/medial
      - Parker AP ratio (sup-inf): vida pozisyonu yukari-asagi
      - Parker ML ratio (lat-med): vida pozisyonu lateral-medial
    
    LAT grafi:
      - TAD-LAT (Baumgaertner, sagittal)
      - Anterior-Posterior position (vida ekseni yon)
      - Parker LAT ratio (anterior-posterior pozisyon)
    
    Not: LAT grafide medial/lateral kavrami yok (sagittal plan). 
    Onun yerine anterior-posterior degerlendirilir.
    """
    kp = keypoints
    view_type = (view_type or 'AP').upper()
    
    if manual_apex is not None and len(manual_apex) == 2:
        apex = (float(manual_apex[0]), float(manual_apex[1]))
        screw_tip = np.array(kp['screw_tip'])
        apex_arr = np.array(apex)
        x_ap_pixel = float(np.linalg.norm(screw_tip - apex_arr))
        _, _, d_ap_pixel = compute_femur_head_geometry(kp)
        method = 'manual'
    else:
        apex, x_ap_pixel, d_ap_pixel, method = compute_apex_baumgaertner(kp)
    
    # TAD (her iki view icin de geometrik olarak ayni hesap, sadece adlandirma farkli)
    tad_pixel_based = x_ap_pixel * pixel_spacing_mm
    if d_ap_pixel > 0:
        tad_baumgaertner = (x_ap_pixel / d_ap_pixel) * D_true_mm
    else:
        tad_baumgaertner = 0
    d_measured_mm = d_ap_pixel * pixel_spacing_mm
    
    # calTAD (Kuzyk 2012): SADECE AP icin anlamli. LAT'ta None doner.
    # Kullanici manual_apex verdiyse calTAD da hesaplanmaz (manuel ovveride respect).
    caltad_apex_point = None
    caltad_mm = None
    caltad_pixel = None
    caltad_method = None
    if view_type == 'AP' and manual_apex is None:
        try:
            caltad_apex_point, caltad_pixel, _, caltad_method = compute_apex_caltad(kp)
            if d_ap_pixel > 0:
                caltad_mm = (caltad_pixel / d_ap_pixel) * D_true_mm
        except Exception:
            # Keypoint eksikse veya hesaplama coktuyse sessizce gec
            caltad_apex_point = None
            caltad_mm = None
    
    # NSA (her iki view'da da neck-shaft acisi olcuiulebilir, gerci LAT'ta klinik anlami farkli)
    neck_line = (kp['head_center'], kp['neck_distal'])
    shaft_line = (kp['shaft_proximal'], kp['shaft_distal'])
    nsa = calculate_line_angle(neck_line, shaft_line)
    if nsa < 90:
        nsa = 180 - nsa
    
    # Cleveland zone - SADECE AP icin
    # LAT grafide bu kavram yok, sadece anterior-posterior pozisyon var
    cleveland_zone = None
    parker_ap_ratio = None
    parker_ml_ratio = None
    parker_intersect = None
    
    if view_type == 'AP':
        # Cleveland 9-zon
        lateral_to_medial_x = kp['head_medial'][0] - kp['head_lateral'][0]
        if abs(lateral_to_medial_x) > 1:
            x_ratio = (kp['screw_tip'][0] - kp['head_lateral'][0]) / lateral_to_medial_x
        else:
            x_ratio = 0.5
        
        if x_ratio < 0.33:
            x_zone = 'lateral'
        elif x_ratio < 0.67:
            x_zone = 'central'
        else:
            x_zone = 'medial'
        
        sup_to_inf_y = kp['head_inferior'][1] - kp['head_superior'][1]
        if abs(sup_to_inf_y) > 1:
            y_ratio = (kp['screw_tip'][1] - kp['head_superior'][1]) / sup_to_inf_y
        else:
            y_ratio = 0.5
        
        if y_ratio < 0.33:
            y_zone = 'superior'
        elif y_ratio < 0.67:
            y_zone = 'central'
        else:
            y_zone = 'inferior'
        
        cleveland_zone = f"{y_zone}_{x_zone}"
        
        # Parker AP (vida-femur eksen kesisimi)
        parker_intersect = line_line_intersection(
            tuple(kp['neck_distal']), tuple(kp['screw_tip']),
            tuple(kp['head_superior']), tuple(kp['head_inferior'])
        )
        
        if parker_intersect:
            sup_y = kp['head_superior'][1]
            inf_y = kp['head_inferior'][1]
            if abs(inf_y - sup_y) > 1:
                parker_ap_ratio = (parker_intersect[1] - sup_y) / (inf_y - sup_y)
            else:
                parker_ap_ratio = 0.5
        else:
            parker_ap_ratio = y_ratio
            parker_intersect = (float(kp['screw_tip'][0]), float(kp['screw_tip'][1]))
        
        parker_ml_ratio = x_ratio
    
    elif view_type == 'LAT':
        # LAT grafide medial/lateral kavrami yok - anterior/posterior var
        # head_medial -> anterior cortex tahmini, head_lateral -> posterior cortex tahmini olarak kullanilir
        # AMA bu keypoint isimleri AP'ye gore. LAT'ta yorumu farkli.
        # Asagidaki hesap "sagittal plane'de vidanin anterior-posterior konumu"nu verir
        
        ap_axis = kp['head_medial'][0] - kp['head_lateral'][0]  # Sagittal axis on radiograph
        if abs(ap_axis) > 1:
            ap_ratio = (kp['screw_tip'][0] - kp['head_lateral'][0]) / ap_axis
        else:
            ap_ratio = 0.5
        
        # Parker LAT: anterior-posterior pozisyon
        if ap_ratio < 0.33:
            ap_position = 'posterior'
        elif ap_ratio < 0.67:
            ap_position = 'central'
        else:
            ap_position = 'anterior'
        
        # LAT'ta "Cleveland zone" yerine "AP position"
        cleveland_zone = f"LAT_{ap_position}"
        parker_ml_ratio = ap_ratio  # Lateral grafide bu "anterior-posterior" demek
        
        # Parker LAT (superior-inferior eksende vida konumu - LAT'ta da gecerli)
        parker_intersect = line_line_intersection(
            tuple(kp['neck_distal']), tuple(kp['screw_tip']),
            tuple(kp['head_superior']), tuple(kp['head_inferior'])
        )
        
        if parker_intersect:
            sup_y = kp['head_superior'][1]
            inf_y = kp['head_inferior'][1]
            if abs(inf_y - sup_y) > 1:
                parker_ap_ratio = (parker_intersect[1] - sup_y) / (inf_y - sup_y)
            else:
                parker_ap_ratio = 0.5
        else:
            parker_ap_ratio = 0.5
            parker_intersect = (float(kp['screw_tip'][0]), float(kp['screw_tip'][1]))
    
    parker_ratio = parker_ap_ratio if parker_ap_ratio is not None else 0.5
    if parker_intersect is None:
        parker_intersect = (float(kp['screw_tip'][0]), float(kp['screw_tip'][1]))
    
    # DOGRU Parker hesabi (Parker 1992) - vida MERKEZI uzerinden
    # AP: parker_si = 0=inf, 1=sup ; parker_ml = 0=lat, 1=med
    # LAT: parker_si = vertikal konum (referans) ; parker_ml = horizontal (klinik konvansiyona gore P-A)
    parker_corrected = compute_parker_ratios(kp, view_type=view_type)
    
    result = {
        'view_type': view_type,
        'TAD_AP_mm': round(tad_baumgaertner, 2),  # Backward compat - LAT'ta TAD-LAT'a denk
        'TAD_baumgaertner_mm': round(tad_baumgaertner, 2),
        'TAD_pixel_calibrated_mm': round(tad_pixel_based, 2),
        'NSA_deg': round(nsa, 2),
        'Cleveland_zone': cleveland_zone or '-',
        'Parker_ratio': round(parker_ratio, 3),
        'Parker_AP_ratio': round(parker_ap_ratio, 3) if parker_ap_ratio is not None else None,
        'Parker_ML_ratio': round(parker_ml_ratio, 3) if parker_ml_ratio is not None else None,
        'Parker_intersection_point': [float(round(parker_intersect[0], 2)), float(round(parker_intersect[1], 2))],
        # Dogru Parker (Parker 1992 orijinal tanim - vida MERKEZI uzerinden)
        # AP grafide: parker_si (0=inf, 1=sup), parker_ml (0=lat, 1=med)
        # LAT grafide: parker_si (vertikal referans), parker_ml (horizontal, klinik konvansiyon P-A)
        'Parker_SI_corrected': parker_corrected['parker_si'],
        'Parker_ML_corrected': parker_corrected['parker_ml'],
        'Parker_screw_center': parker_corrected['screw_center'],
        'femur_head_diameter_measured_mm': round(d_measured_mm, 2),
        'femur_head_diameter_assumed_mm': D_true_mm,
        'apex_point': [float(round(apex[0], 2)), float(round(apex[1], 2))],
        'x_ap_pixel': round(x_ap_pixel, 2),
        'apex_method': method,
        # calTAD (sadece AP icin dolu, manuel apex disinda)
        'calTAD_AP_mm': round(caltad_mm, 2) if caltad_mm is not None else None,
        'calTAD_apex_point': (
            [float(round(caltad_apex_point[0], 2)), float(round(caltad_apex_point[1], 2))]
            if caltad_apex_point is not None else None
        ),
        'calTAD_method': caltad_method,
    }
    
    # LAT'ta TAD_LAT_mm da return et (acik adlandirma)
    if view_type == 'LAT':
        result['TAD_LAT_mm'] = round(tad_baumgaertner, 2)
    
    return result


def calculate_failure_risk(params):
    """
    Failure risk skoru (0-100).
    AP grafide tum parametreler degerlendirilir.
    LAT grafide sadece TAD-LAT ve anterior-posterior pozisyon degerlendirilir.
    Klinik karar AP+LAT birlikte verilmeli (combined TAD baumgaertner cut-off: 25 mm)
    """
    score = 0
    risk_factors = []
    view_type = params.get('view_type', 'AP').upper()
    
    tad = params.get('TAD_AP_mm', 0) or 0
    tad_label = 'TAD-LAT' if view_type == 'LAT' else 'TAD-AP'
    
    # AP grafide single-plane cut-off 15 mm (Baumgaertner)
    # LAT grafide tek basina daha az anlamli ama yine bilgi olarak verelim
    if view_type == 'AP':
        if tad > 15:
            score += 30
            risk_factors.append(f"{tad_label}>15mm ({tad}mm) - cut-out riski")
        elif tad > 10:
            score += 15
            risk_factors.append(f"{tad_label} 10-15mm ({tad}mm) - sinirda")
    else:  # LAT
        # LAT'ta tek basina yorum yapilmaz ama yuksek deger uyari verir
        if tad > 15:
            score += 15  # Daha dusuk agirlik
            risk_factors.append(f"{tad_label}>15mm ({tad}mm) - kombine TAD'a katki yuksek olabilir")
    
    nsa = params.get('NSA_deg', 130) or 130
    if view_type == 'AP':  # NSA klinik anlami AP'de
        if nsa < 120:
            score += 25
            risk_factors.append(f"NSA<120 ({nsa}) - varus")
        elif nsa > 140:
            score += 10
            risk_factors.append(f"NSA>140 ({nsa}) - valgus")
    
    cz = params.get('Cleveland_zone', '') or ''
    if view_type == 'AP':
        if 'superior' in cz:
            score += 20
            risk_factors.append(f"Superior zon ({cz}) - cut-out predispozisyonu")
        elif 'inferior' in cz:
            score += 5
    elif view_type == 'LAT':
        # LAT'ta anterior pozisyon yuksek cut-out riskli
        if 'anterior' in cz:
            score += 15
            risk_factors.append(f"LAT anterior pozisyon ({cz}) - cut-out riski")
        elif 'posterior' in cz:
            score += 10
            risk_factors.append(f"LAT posterior pozisyon ({cz}) - posterior cut-through riski")
    
    if view_type == 'AP':
        pr = params.get('Parker_AP_ratio', 0.5) or 0.5
        if pr < 0.4:
            score += 15
            risk_factors.append(f"Parker AP {pr} - SUPERIOR malpozisyon")
        elif pr > 0.6:
            score += 10
            risk_factors.append(f"Parker AP {pr} - INFERIOR malpozisyon")
    elif view_type == 'LAT':
        # LAT'ta Parker AP ratio yine sup-inf ama lateral grafide
        pr = params.get('Parker_AP_ratio', 0.5) or 0.5
        if pr < 0.4 or pr > 0.6:
            score += 5
            risk_factors.append(f"LAT Parker {pr} - santral degil")
    
    if score >= 50:
        category = "YUKSEK"
    elif score >= 30:
        category = "ORTA"
    elif score >= 15:
        category = "DUSUK"
    else:
        category = "MINIMAL"
    
    return {
        'view_type': view_type,
        'risk_score': score,
        'category': category,
        'risk_factors': risk_factors,
        'note': 'LAT tek basina yorumlanmamali, AP ile birlikte degerlendirilmeli (combined TAD 25mm cut-off)' if view_type == 'LAT' else None,
    }
