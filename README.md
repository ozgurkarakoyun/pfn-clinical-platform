# PFN Klinik Platformu — Iki Yeni Ozellik

## Eklenen / Degistirilen 4 dosya

| # | Dosya | GitHub'da yolu | Aciklama |
|---|-------|----------------|----------|
| 1 | `patients.py` | `routes/patients.py` | Yeni `/<id>/neighbors` ve `/export-xlsx` endpoint'leri |
| 2 | `patient_detail.html` | `templates/patient_detail.html` | Alt kisma Onceki/Sonraki vaka navigasyonu + ok tusu kisayolu |
| 3 | `admin_patient_list.html` | `templates/admin_patient_list.html` | Excel indir butonu (CSV butonu kaldi) |
| 4 | `requirements.txt` | `requirements.txt` | `openpyxl==3.1.2` eklendi |

## Deploy yontemi

GitHub web UI uzerinden her dosyayi ilgili yola yapistirip commit et. Railway
otomatik yeniden deploy yapacak. `openpyxl` paketi requirements.txt'ye
eklendigi icin Railway build sirasinda otomatik kuracak.

Mevcut CSV indir butonu bozulmadi — Excel ile yan yana duruyor.

## Test sirasi

1. `/admin` sayfasinda yesil "Excel indir" butonu cikmis olmali
2. Bir hastaya gir (ornegin `/patient/1`) — en altta vaka navigasyon karti
3. Sag/sol ok tuslari ile sirayla gezinmeyi dene
4. Excel'i indir, 3 sayfa kontrol et:
   - **Hasta Verileri**: 228 satir, kolonlar TAD-AP, TAD frogleg, TAD toplam,
     NSA, Cleveland (AP + LAT ayri), Parker AP/ML, risk skoru
   - **Cleveland Dagilimi**: AP ve frogleg zonlarinin sayilari + yuzdeleri
   - **Istatistikler**: tum hastalar + outcome bazli (kaynama / failure /
     belirsiz) alt gruplama, n / ortalama / SS / medyan / min-max / IQR

## Onemli notlar

- Doktor hesabi navigasyon karini sadece kendi olusturdugu hastalar arasinda
  goruyor (yetki kontrolu backend'de). Admin tum 228 hasta arasinda gezebilir.
- Silinmis hasta ID'leri varsa (ornegin 1, 2, 4, 5 — 3 silinmis) navigasyon
  otomatik atlar; "ID+1" varsayimi yok, DB'den gercek komsuyu bulur.
- Excel'de TAD Toplam sutunu sadece hem AP hem LAT olcumu olan hastalarda
  doluyor (Baumgaertner tam metodu). Sadece AP olanlar icin bos kaliyor —
  istatistik sayfasinda n degerinden bu acikca gorulebiliyor.
- Ok tusu kisayolu input/textarea/select icindeyken devreye girmiyor (yanlislikla
  veri girerken sayfa atlanmasin diye).
