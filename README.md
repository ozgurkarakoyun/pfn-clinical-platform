# PFN Klinik Platformu — Iki Tur Degisiklik (toplam)

## Eklenen / Degistirilen 6 dosya

GitHub'da her dosyayi belirtilen yola yapistirip commit et. Railway otomatik
yeniden deploy yapacak.

| # | Dosya | GitHub yolu |
|---|-------|-------------|
| 1 | `patients.py` | `routes/patients.py` |
| 2 | `models.py` | `models.py` |
| 3 | `patient_detail.html` | `templates/patient_detail.html` |
| 4 | `admin_patient_list.html` | `templates/admin_patient_list.html` |
| 5 | `postop_analyzer.html` | `templates/postop_analyzer.html` |
| 6 | `requirements.txt` | `requirements.txt` (`openpyxl==3.1.2` eklendi) |

## Yapilan tum degisiklikler

### Hasta detayi sayfasi (`/patient/X`)

- **En altta vaka navigasyon karti**: Onceki / Sonraki vaka butonlari ile
  konum gostergesi (Vaka N / 228)
- **Klavye kisayolu**: sol/sag ok tuslari ile gezinti (input/textarea
  icindeyken devre disi)
- **Vaka no yazip git**: Numara yazip Enter veya Git butonu — gecersiz/erisilemez
  ID'leri yakalar
- **Auto-next toggle**: "Duzeltme sonrasi otomatik sonraki vakaya gec" —
  isaretliyse, sonuc guncelle / AO sinifi degistir / manuel AO kaydet
  islemlerinden sonra otomatik bir sonraki vakaya geciyor. Tercih localStorage'da
  hatirlaniyor. Default kapali — kullanici acmadan klasik davranis surer.
- **Duzeltildi rozeti**: Hasta basliginin yaninda. AO veya keypoint duzeltilmis
  bir vakada `✏️ Duzeltildi (AO + Keypoint)` gibi rozet cikiyor.
- **Komsu vakalarda da rozet**: Onceki/sonraki vaka butonlarinin ustunde de
  ✏️ isareti gosteriliyor — yani henuz acmadan o vakaya el degmis mi gorebiliyorsun.

### Postop analyzer sayfasi (`/postop-analyzer/X`)

- **En altta navigasyon karti**: Onceki / Sonraki vakaya butonlari
  (hasta detayina yonlendiriyor)
- **"Tamam, Sonraki Vakaya Gec" yesil butonu**: Keypoint duzeltmesi
  bittiginde tek tikla bir sonraki hastanin detayina gec. Son vaka ise
  buton "Hasta Detayina Don" oluyor.
- Keypoint suruklemelerinin zaten otomatik kayit oldugu hakkinda kisa not.

### Admin hasta listesi (`/admin`)

- **"Duz." kolonu**: Her satirda duzeltme tipi rozeti
  (`✏️ AO`, `✏️ KP`, `✏️ AO+KP`)
- **Duzeltme filtresi**: Sadece duzeltilmis veya sadece duzeltilmemis
  vakalari filtrele
- **Alt satirda toplu sayim**: "Toplam 228 hasta · Duzeltilmis: 47" gibi
- **Excel indir butonu** (onceki turdan): 3 sayfa — Hasta Verileri,
  Cleveland Dagilimi, Istatistikler

### Excel dosyasi (`/api/patients/export-xlsx`)

Hasta Verileri sayfasinda iki yeni kolon:
- **AO Manuel Duz.** (`Evet` / bos)
- **Keypoint Duz.** (`AP` / `LAT` / `AP, LAT` / bos)

## Auto-next nasil isliyor

1. Doktor `/patient/5` sayfasinda
2. Auto-next checkbox'ini bir defa isaretliyor (artik tarayicida hatirlaniyor)
3. AO sinifini degistirip Kaydet'e basiyor
4. Yesil bir banner: "✓ Kaydedildi - Sonraki vakaya geciliyor (#6)..."
5. 600 ms sonra `/patient/6`'ya yonleniyor
6. 200+ hastayi sirayla gezerken her vaka icin sadece duzeltmeye odaklaniyor

Postop analyzer'da keypoint suruklemeleri **her sefer otomatik kayit** olur
(mevcut davranis); orada "Tamam, Sonraki Vakaya Gec" butonu kullanicinin
"bu vakayi onayladim" sinyalidir — yani isteyerek "sonraki vaka" diyor.

## Test sirasi

1. **Liste**: `/admin` sayfasinda yeni "Duz." kolonu ve filtre dropdown'unu gor
2. **Detay**: `/patient/1` ac, en altta navigasyon kartini gor
3. **Auto-next**: Checkbox'i isaretle, sonra herhangi bir kaydet butonu →
   sonraki vakaya gecer
4. **Jump-to**: Numara yaz (ornek `47`) → o vakaya gider
5. **Klavye**: → tusuna bas → sonraki vakaya gider
6. **Rozet**: Daha once keypoint surukledigin bir vaka acildiginda baslikta
   `✏️ Duzeltildi (Keypoint)` rozeti goruluyor
7. **Excel**: Admin liste → "Excel indir" → Hasta Verileri sayfasinda
   "AO Manuel Duz." ve "Keypoint Duz." kolonlari dolmus halde

## Onemli notlar

- Backend ve frontend birlikte calisir; `models.py` deploy edilmezse
  patient_detail rozetleri bos goruntulenir
- "Duzeltildi" tespiti DB'de zaten var olan flag'lere dayaniyor
  (`preop_analyses.manual_corrected`, `postop_analyses.keypoints_manual_corrected`).
  Veri tabaninda migration gerek yok.
- Auto-next default KAPALI. Kullanici bilincli olarak acsin diye boyle. Acinca
  tarayici localStorage'inda saklaniyor — bilgisayar/tarayici basina ayri.
- Jump-to'da doktor sadece kendi olusturdugu hastalara gidebilir; admin tum 228 hastaya.
