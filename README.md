# Maliyet Asistanı

https://github.com/user-attachments/assets/13f0186f-5574-404d-8d59-dfab91390e43

Bir buçuk dakikalık Türkçe tanıtım. **Video sessiz başlar, sesi hoparlör simgesinden aç.** Konuşan ses bilgisayarla üretildi, videodaki firmalar, kişiler ve kayıtlar uydurma. Video açılmazsa [buradan indir](https://github.com/Avdylresuldev/insaat-maliyet-asistani/raw/main/docs/tanitim.mp4).

İnşaat şirketine gelen hakediş, fatura ve teklifi okur, sözleşmeyle karşılaştırır. **Fazla istenen parayı kuruşuna kadar bulur, belgenin üstünde kırmızıyla gösterir, firmaya ne yazılacağını hazırlar.** Teklifleri yan yana dizer, bütçenin nerede olduğunu raporlar.

*Reads progress claims, invoices, offers and e-mails for a construction company, checks every line against the contract, circles the mistake on the PDF, works out how much was overcharged and drafts the reply. Runs on your own computer.*

![Ana sayfa](docs/bugun.png)

## Hemen dene

**Windows, hiçbir şey kurmadan:**

1. [MaliyetAsistani.exe dosyasını indir](https://github.com/Avdylresuldev/insaat-maliyet-asistani/releases/latest/download/MaliyetAsistani.exe).
2. Çift tıkla. Windows uyarı verirse **Ek bilgi**, sonra **Yine de çalıştır** de. Uyarı, dosyanın ücretli bir imzası olmadığı için çıkar.
3. Siyah pencerede **1** yazıp Enter'a bas. Tarayıcı kendiliğinden açılır.

**Mac ve Linux** (Python 3.11 ya da yenisi gerekir):

```bash
git clone https://github.com/Avdylresuldev/insaat-maliyet-asistani
cd insaat-maliyet-asistani
./baslat.sh --demo
```

Windows'ta kaynak koddan çalıştırmak istersen `baslat.bat` dosyasına çift tıkla.

## İki dakikalık örnek

1. Sarı levhada **5.340.500 TL** yazıyor: bekleyen belgelerde sözleşmeden fazla istenen para.
2. En üstteki iş: **Aynı hakediş ikinci kez gelmiş.** E-posta ekinden alınmış. **Reddet** de.
3. **Birim fiyat sözleşmeden yüksek** işini aç. Beton 3.150 TL yazılmış, sözleşmede 2.950 TL. Yanlış sayı çizili, firmaya gidecek mesaj hazır.
4. Üstteki satırdan düzeltilmiş hakedişi indir ve kutuya bırak. İş kapanır, levhadaki rakam düşer.
5. **Teklifler** sayfasında en ucuz görünen teklifte sulamanın yazılmadığını gör. Biri KDV'li yazmış, program çıkarmış.
6. **Rapor** sayfasında bütçenin ne kadarı kullanıldı, ne kadar fazla ödeme önlendi, bak.

| Hakediş, yanlışı işaretli | Teklif karşılaştırma |
| --- | --- |
| ![Belge](docs/belge.png) | ![Teklifler](docs/teklifler.png) |

## Kendi şirketinde kullan

1. Programı aç, **2** yaz. Şirket adını, kullanıcı adını ve parolanı gir.
2. Boş sözleşme şablonunu indir, iş kalemlerini, miktarları ve birim fiyatları yaz, kutuya bırak.
3. Hakediş PDF'lerini ya da e-posta dosyalarını (.eml) aynı kutuya bırak. Ne olduğunu program anlar.
4. Her firmanın hakediş düzeni farklıysa **Yönetim** sayfasından Claude anahtarı gir. Anahtarsız program yalnızca örnekteki tablo düzenini okur.

**ERP'ye bağlamak için** Yönetim sayfasından bağlantı anahtarı oluştur. ERP, Power Automate ya da n8n belgeyi `POST /api/belgeler` ile gönderir, onaylı satırları `GET /api/onayli` ile alır. Hazır ERP eklentisi yoktur, bağlantı bu iki adresle kurulur.

**Ofisteki herkes için** bir sunucuya Docker ile kurulur:

```bash
docker compose up -d
docker compose logs      # ilk kurulum adresi ve kodu burada yazar
```

Program yalnızca o makineden açılır. Ağa açarken önüne https sağlayan nginx ya da Caddy koy, ayarları `.env.example` dosyasında. Parolanı unutursan: `python -m maliyet parola KULLANICI`.

## Neleri yakalar

| Sorun | Söylediği |
| --- | --- |
| Birim fiyat sözleşmeden yüksek | Doğru fiyat, fazla istenen para, firmaya hazır mesaj |
| Aynı hakediş ikinci kez gelmiş | İlk onaylanan belge, reddet düğmesi |
| Sözleşmede olmayan iş | Ek iş onayını kimden isteyeceğin |
| Yapılan iş sözleşme miktarını geçti | Önceki hakedişlerle toplamı, metraj ölçtür |
| Satır ya da toplam yanlış hesaplanmış | Doğru hesap |
| Teklifte eksik iş var ya da KDV'li yazılmış | Aynı tabanda karşılaştırma |
| Firma ödemesini soruyor | Kayıtlardaki duruma göre hazır cevap |
| Bütçenin yüzde 90'ı doldu | Kalan işi hesaplat |

## Nasıl çalışır

```mermaid
flowchart LR
  A[PDF ya da<br>e-posta] --> B[Claude ya da kurallar<br>alanları okur] --> C{Kod sözleşmeyle<br>karşılaştırır}
  C -- uygun --> D[İnsan onaylar]
  C -- fark var --> E[Yanlışı PDF'te çizer,<br>fazla parayı hesaplar]
  E --> F[Firmaya hazır<br>mesaj] --> A
  D --> G[Rapor, Excel, ERP]
```

| Dosya | Görevi |
| --- | --- |
| `oku.py` | PDF, e-posta ve Excel okur |
| `kontrol.py` | Bütün hesaplar ve teklif karşılaştırma |
| `yer.py` | Yanlış sayının PDF'teki yerini bulur |
| `rehber.py` | Sorunu yapılacak işe ve hazır mesaja çevirir |
| `depo.py`, `vt.py` | Sözleşmeler, belgeler, kararlar, rapor |
| `maskeleme.py` | Kişisel bilgiyi Claude'a gitmeden gizler |
| `hesap.py`, `calistir.py` | Kurulum, giriş, başlatma |

**Kararlar ve nedenleri**

- **Model yalnızca okur, hesap yapmaz.** Sayılar belgede yazdığı gibi alınır, çarpma ve toplama kodda yapılır.
- **Fazla para iki kez sayılmaz.** Aynı satır hem pahalı hem fazlaysa toplam, belgenin tutarını geçemez.
- **Sorunlu belgeyi yalnızca yönetici, nedenini yazarak onaylar.** İkinci kez gelen belge hiç onaylanamaz.
- **Eksik teklif önerilmez.** Toplamı düşük görünse de önce tamamlatılır.
- **Program ödeme yapmaz.** Yalnızca kararı kaydeder.

## Ölçüm

`python degerlendir.py` 500 doğru yapay hakedişe bilerek hata koyar:

| Konan hata | Yakalanan | Fazla para doğru |
| --- | --- | --- |
| Birim fiyat yüksek | 500/500 | 500/500 |
| Sözleşmede olmayan iş | 500/500 | 500/500 |
| Satır çarpımı yanlış | 500/500 | 500/500 |
| **Bir liradan az yanlış çarpım** | **0/500** | |
| Sözleşme miktarı aşılmış, toplam yanlış | 500/500, 500/500 | |
| Doğru hakedişte boş alarm | 0/500 | |

Bir liranın altındaki fark yuvarlama sayılır ve bilerek geçilir. Bu ölçüm hesapları sınar; PDF okumanın gerçek belgelerdeki başarısını göstermez.

## Güvenlik ve KVKK

- Belgeler ve kayıtlar senin bilgisayarında durur. Anahtar girmezsen hiçbir şey dışarı çıkmaz.
- Claude anahtarı girersen belgenin yazısı Anthropic'e gider. T.C. kimlik no, telefon, IBAN, e-posta, kart ve plaka önce gizlenir. **Kişi ve firma adları ile fiyatlar gizlenmez.**
- Kimin neyi onayladığı ve reddettiği kayıtlıdır.

Aydınlatma metni, sözleşmeler ve yurt dışına aktarım şartları şirketin sorumluluğundadır, bir hukukçuya danış.

## Sınırlar

- Örnek proje, firmalar ve fiyatlar uydurma. Gerçek hakedişlerdeki okuma başarısı ölçülmedi.
- Claude ile okuma sahte cevaplarla test edildi, gerçek modelle ölçülmedi.
- Taranmış PDF okunmaz, içinde yazı olan PDF gerekir.
- Teminat kesintisi, stopaj, avans mahsubu ve fiyat farkı formülü hesaplanmaz. Dövizli sözleşme yok.
- E-posta kutusuna kendisi bağlanmaz, `.eml` dosyası bırakılır ya da bağlantı ile gönderilir.

## Geliştirme

```bash
pip install -r requirements-gelistirme.txt
pytest
```

Yazı tipi: Fira Sans (SIL Open Font License).
