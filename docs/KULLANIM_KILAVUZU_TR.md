# AntigravityEye — Türkçe Kullanım Kılavuzu

**AntigravityEye**, Google Antigravity modellerinin düşünme sürelerini, düşünce içeriklerini, anahtar kelime bazlı düşünce → işlem eşleştirmesini, dosya/komut ayak izlerini, tahmini token/maliyet tüketimini ve aktif skill/politikaları yerel olarak incelemenizi sağlayan sıfır bağımlılıklı gözlemlenebilirlik panelidir.

---

## 1. Gereksinimler

- **Python 3.9 veya üzeri** (`python --version` veya `py --version` ile kontrol edebilirsiniz)
- **Harici paket gerekmez** (`pip install` yapılmaz; yalnızca Python standart kütüphanesi kullanılır)
- İşletim Sistemi: Windows (önerilen başlatıcılarla), macOS veya Linux (`python3 backend/server.py`)

---

## 2. Başlatma Yöntemleri

### A. Windows (`AntigravityEye.bat` ve `AntigravityEye.ps1`)
1. Proje klasöründeki **`AntigravityEye.bat`** dosyasına çift tıklayın.
2. Sunucu `http://127.0.0.1:8765` adresinde başlar ve tarayıcınız otomatik açılır.
3. Parametreli başlatmak için PowerShell'de **`AntigravityEye.ps1`** kullanın:
```powershell
.\AntigravityEye.ps1 -Port 9000
.\AntigravityEye.ps1 -Demo
.\AntigravityEye.ps1 -NoBrowser
```

### B. macOS (`AntigravityEye.command` ve `AntigravityEye.sh`)
1. Finder üzerinden **`AntigravityEye.command`** dosyasına çift tıklayın (ilk seferde izin gerekirse: `chmod +x AntigravityEye.command`).
2. Veya Terminal'den çalıştırın:
```bash
./AntigravityEye.sh
```

### C. Linux (`AntigravityEye.sh`)
```bash
chmod +x AntigravityEye.sh
./AntigravityEye.sh
```

### D. Doğrudan Python ile Başlatma
```bash
python3 backend/server.py --port 8765
```

---

## 3. Üst Kontrol Çubuğu

- **Kaynak Seçimi (`Otomatik` / `Lokal` / `Demo`):**
  - **Otomatik:** Önce makinenizdeki `~/.gemini/antigravity/brain/` (ve CLI/IDE) loglarını tarar; okunabilir oturum yoksa otomatik olarak `demo_data/` verisine geçer.
  - **Lokal:** Yalnızca kendi bilgisayarınızdaki gerçek Antigravity oturumlarını listeler.
  - **Demo:** Proje içindeki sentetik örnek oturumu (`demo-session-001`) gösterir.
- **Dil Seçimi (`TR` | `EN`):** Arayüz yalnızca Türkçe ve İngilizce destekler. Seçiminiz tarayıcıda (`localStorage`) saklanır.
- **Yenile:** Diskten en güncel oturum ve politika verilerini tekrar okur.

---

## 4. Arayüz Sekmeleri ve Kullanım

### 1. Genel Bakış
- **KPI Kartları:** Toplam oturum sayısı, ortalama düşünme süresi, toplam token ve tahmini düşünme token'ı, **Cache isabet oranı (%)** ve **tahmini maliyet (USD)**.
- **Grafikler:** En çok kullanılan modeller ve en sık çağrılan araçlar.
- **Oturumlar Tablosu:** Herhangi bir oturuma tıkladığınızda doğrudan o oturumun **Yörünge & Düşünme Süreleri** sekmesi açılır.

### 2. Anahtar Kelime → Düşünce & İşlem
Modelin tam olarak **neyi düşündüğü anda hangi işlemi yaptığını** görmek için tasarlanmıştır:
1. Arama kutusuna bir kelime veya ifade yazın (ör. `cache`, `security`, `refactor`).
2. İsteğe bağlı olarak **Regex** kutucuğunu işaretleyin veya açılır listeden belirli bir oturumu seçin.
3. **Ara** butonuna basın (veya `Enter`).
4. Her sonuç kartında **sol tarafta** anahtar kelimenin sarı ile vurgulandığı `thinking` bloğu, **sağ tarafta** ise modelin o düşünceden hemen sonra başlattığı `tool_calls` listesi, parametreleri ve sonuç durumu yer alır.

### 3. Yörünge & Düşünme Süreleri
- Seçili oturumdaki tüm adımları kronolojik sırada gösterir.
- Her adımda süre çubuğu, model adı, `input / cache / output` token dağılımı ve genişletilebilir düşünme metni bulunur.
- Log dosyasında boyut nedeniyle kırpılmış uzun çıktılarda **Tam İçeriği Yükle** butonuna basarak `transcript_full.jsonl` içindeki tam metni çekebilirsiniz.

### 4. Giriş-Çıkış Ayak İzi
Seçili oturumda modelin temas ettiği tüm noktaları 6 başlıkta toplar:
- **Okunan Dosyalar** (`read_file`, `view_file`)
- **Düzenlenen / Oluşturulan Dosyalar** (`edit_file`, `write_file`)
- **Girilen Klasörler**
- **Çalıştırılan Komutlar** (`run_command`, çıkış kodu `exit 0` / hata ve süre bilgisiyle)
- **Web Aramaları & URL'ler**
- **Alt Ajanlar (Subagents)** (`invoke_subagent` rol ve model bilgisiyle)

### 5. Skill & Politikalar
- Makinenizdeki Built-in, Global ve Plugin skill'lerini, kuralları (`rules`), MCP sunucularını ve `hooks.json` tanımlarını listeler.
- İncelenen oturumlarda `read_file` ile fiilen okunup devreye giren skill'ler **"Oturumda Aktive Edildi"** rozetiyle işaretlenir.

### 6. Canlı Akış (Opsiyonel Hook Telemetrisi)
Antigravity çalışırken adımları milisaniye hassasiyetinde canlı izlemek için:
- **Windows (PowerShell):** `.\scripts\install-hooks.ps1` (kaldırmak için `.\scripts\uninstall-hooks.ps1`)
- **macOS & Linux (Bash):** `./scripts/install-hooks.sh` (kaldırmak için `./scripts/uninstall-hooks.sh`)

Bu komut `~/.gemini/config/hooks.json` dosyasına mevcut hook'larınızı bozmadan `antigravity-eye-telemetry` kaydını ekler.

---

## 5. `/AntigravityEye` Skill'i ile Kullanım

Antigravity sohbetinde doğrudan `/AntigravityEye` yazarak veya ajandan mevcut oturumun düşünme süreçlerini, ayak izini ya da token tahminini analiz etmesini isteyerek kurulu global skill'i tetikleyebilirsiniz.

---

## 6. Gizlilik ve Sorun Giderme

- **%100 Lokal:** Sunucu yalnızca `127.0.0.1` üzerinde çalışır; dışarıya hiçbir veri gönderilmez.
- **Port 8765 meşgulse:** `.\AntigravityEye.ps1 -Port 8770` (Windows) veya `./AntigravityEye.sh --port 8770` (macOS/Linux) ile farklı port seçebilirsiniz.
- **Lokal oturum görünmüyorsa:** Üst çubuktan **Demo** modunu seçerek arayüzü örnek veriyle test edebilir, gerçek oturumların `~/.gemini/antigravity/brain/` altında oluştuğundan emin olabilirsiniz.
