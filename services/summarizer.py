import os
import re

# .env içindeki USE_HF=1 ise güçlü model, yoksa hızlı/heüristik
USE_HF = os.getenv("USE_HF", "1") == "1"

# -------------------------------------------------
# 0) Yardımcı: metni temizle
# -------------------------------------------------
def clean_text(text: str) -> str:
    """
    PDF'ten gelen metin bazen:
    - satır satır bölünmüş
    - sayfa numaraları var
    - linkler var
    - çok kısa satırlar var
    Bunları topluca düzeltir.
    """
    if not text:
        return ""
    # satırlara böl, çok kısa olanları at
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if len(ln) > 3]

    txt = " ".join(lines)

    # çift boşlukları toparla
    txt = re.sub(r"\s+", " ", txt)

    # URL'leri temizle
    txt = re.sub(r"http[s]?://\S+", "", txt)

    # sayfa numarası gibi tek başına duran 1-2 haneli şeyleri biraz azalt
    txt = re.sub(r"\b\d{1,2}\b", "", txt)

    return txt.strip()


# -------------------------------------------------
# 1) Hızlı / stabil özetleyici (NLTK)
# -------------------------------------------------
def simple_summarize(text: str, max_sentences: int = 6) -> str:
    """
    Bu özetleyici: Cümleleri puanlar, en önemli olanları alır.
    PDF dağınıksa HF'ten daha tutarlı sonuç verebilir.
    """
    import nltk
    nltk.download("punkt", quiet=True)
    from nltk.tokenize import sent_tokenize

    text = clean_text(text)
    sentences = [s.strip() for s in sent_tokenize(text) if s.strip()]
    if not sentences:
        return ""

    from collections import Counter

    words = [
        w.lower().strip(".,;:?!()[]\"'")
        for s in sentences
        for w in s.split()
    ]
    # kelime frekansları
    freq = Counter(w for w in words if w.isalpha())

    scored = []
    for s in sentences:
        ws = s.split()
        score = sum(freq.get(w.lower().strip(".,;:?!()[]\"'"), 0) for w in ws) / (
            len(ws) + 1
        )
        scored.append((score, s))

    # en yüksek puanlı cümleleri al
    top = [s for _, s in sorted(scored, key=lambda x: x[0], reverse=True)[:max_sentences]]

    # orijinal sırayı koru
    order = {s: i for i, s in enumerate(sentences)}
    top_sorted = sorted(top, key=lambda s: order.get(s, 0))
    return " ".join(top_sorted)


# -------------------------------------------------
# 2) Hugging Face pipeline (varsa)
# -------------------------------------------------
_hf_pipeline = None

def _load_hf():
    global _hf_pipeline
    if _hf_pipeline is None:
        from transformers import pipeline
        # burayı istersen daha küçük modele çevirebilirsin
        _hf_pipeline = pipeline("summarization", model="facebook/bart-large-cnn")
    return _hf_pipeline


def hf_summarize_safe(text: str) -> str:
    """
    HF modelleri çok uzun metinlerde 'index out of range' atabiliyor.
    O yüzden metni küçük chunk'lara bölüp tek tek özetleyip sonra birleştiriyoruz.
    """
    text = clean_text(text)
    if not text:
        return ""

    nlp = _load_hf()

    # 1) karakter bazlı chunk'lama (çok kaba ama işe yarıyor)
    max_chunk_len = 900
    chunks = []
    t = text
    while t:
        chunk = t[:max_chunk_len]
        chunks.append(chunk)
        t = t[max_chunk_len:]

    partials = []
    for ch in chunks:
        if len(ch) < 50:
            continue
        out = nlp(
            ch,
            max_length=256,
            min_length=80,
            do_sample=False,
        )[0]["summary_text"]
        partials.append(out)

    if not partials:
        return ""

    # 2) parça özetlerini topla, son bir kez daha kısalt
    joined = "\n".join(partials)
    final = nlp(
        joined,
        max_length=220,
        min_length=80,
        do_sample=False,
    )[0]["summary_text"]
    return final


# -------------------------------------------------
# 3) Başlık algılayıcı
# -------------------------------------------------
def split_by_headings(text: str):
    """
    PDF'ten gelen metni kaba başlıklara böler.
    Tam isabetli değil ama 'GİRİŞ', '1.', '2.' gibi yerleri yakalar.
    """
    parts = []
    current_title = None
    current_body = []

    for line in text.splitlines():
        l = line.strip()
        if not l:
            continue

        # tümü büyükse veya başında sayı+nokta varsa başlık kabul et
        is_heading = l.isupper() or (len(l) > 2 and l[:1].isdigit() and l[1:2] == ".")
        if is_heading:
            # önceki bölümü kaydet
            if current_title or current_body:
                parts.append((current_title, "\n".join(current_body)))
            current_title = l
            current_body = []
        else:
            current_body.append(l)

    # son parçayı ekle
    if current_title or current_body:
        parts.append((current_title, "\n".join(current_body)))

    # Eğer hiç başlık bulunamadıysa, bütün metni tek parça olarak döndür
    if not parts:
        return [(None, text)]
    return parts


# -------------------------------------------------
# 4) Asıl özetleyici fonksiyonlar
# -------------------------------------------------
def summarize_chunk(text: str) -> str:
    """
    Tek bir metin bloğunu özetler.
    - Metin çok uzun ve bozuksa: simple
    - Metin makul ve USE_HF=1 ise: HF
    """
    text = clean_text(text)
    if not text:
        return ""

    # Çok uzun veya çok dağınık metinde HF yerine stabil moda geç
    if len(text) > 1400 and not USE_HF:
        return simple_summarize(text, max_sentences=7)

    if USE_HF:
        # HF kullan ama güvenli versiyon
        return hf_summarize_safe(text)
    else:
        return simple_summarize(text, max_sentences=7)


def summarize_pages(pages: list[str]) -> str:
    """
    PDF'ten gelen her sayfayı:
    1) temizle
    2) başlıklara ayır
    3) her bölümü ayrı özetle
    4) en sonda tek özet hâline getir
    """
    section_summaries: list[str] = []

    for p in pages:
        p = clean_text(p)
        if not p or len(p) < 20:
            continue

        # Sayfayı başlıklara göre böl
        parts = split_by_headings(p)

        for title, body in parts:
            if not body or len(body) < 20:
                continue
            body_sum = summarize_chunk(body)
            if not body_sum:
                continue
            if title:
                section_summaries.append(f"{title}\n{body_sum}")
            else:
                section_summaries.append(body_sum)

    if not section_summaries:
        return ""

    # Bölüm özetlerini birleştir
    combined = "\n\n".join(section_summaries)

    # Hepsini tekrar kısalt (burada hafif yöntemi kullanmak daha stabil)
    final = simple_summarize(combined, max_sentences=10)
    return final
