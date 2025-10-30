import os
from flask import Flask, render_template, request, redirect, url_for
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, UserMixin, current_user
)
from sqlalchemy import select
from dotenv import load_dotenv

from models import init_db, SessionLocal, User
from services.extractor import extract_pdf_text
from services.summarizer import summarize_pages
from services.billing import ensure_monthly_renew, charge_for_pages

# Ortam değişkenlerini yükle (.env)
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "change_me")

# (İsteğe bağlı) Maks. dosya boyutu: 30 MB
app.config['MAX_CONTENT_LENGTH'] = 30 * 1024 * 1024

# Login yönetimi
login_manager = LoginManager(app)
login_manager.login_view = "login"

# Flask-Login için hafif wrapper
class U(UserMixin):
    def __init__(self, user: User):
        self._user = user
        self.id = str(user.id)
        self.email = user.email
        self.credits = user.credits
        self.plan = user.plan

    @property
    def wrapped(self):
        return self._user

@login_manager.user_loader
def load_user(user_id):
    db = SessionLocal()
    try:
        user = db.get(User, int(user_id))
        if user:
            return U(user)
    finally:
        db.close()
    return None

# ✅ Flask 3.1+: veritabanını uygulama başlarken hazırla
with app.app_context():
    init_db()

# Anasayfa
@app.route("/")
def index():
    return render_template("index.html")

# Kayıt ol
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        db = SessionLocal()
        try:
            exists = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if exists:
                return render_template("signup.html", error="Bu e-posta zaten kayıtlı.")
            u = User(email=email)
            u.set_password(password)
            # başlangıç kredisi
            from services.billing import DEFAULT_CREDITS
            u.credits = DEFAULT_CREDITS
            db.add(u)
            db.commit()
            login_user(U(u))
            return redirect(url_for("dashboard"))
        finally:
            db.close()
    return render_template("signup.html")

# Giriş yap
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")
        db = SessionLocal()
        try:
            u = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
            if not u or not u.check_password(password):
                return render_template("login.html", error="Geçersiz bilgiler")
            login_user(U(u))
            return redirect(url_for("dashboard"))
        finally:
            db.close()
    return render_template("login.html")

# Çıkış
@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))

# Dashboard - PDF yükle & özetle
@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    result = None
    error = None

    if request.method == "POST":
        file = request.files.get("pdf")
        if not file:
            error = "Lütfen bir PDF yükleyin."
        else:
            # Kullanıcıyı DB'den çek, aylık kredi yenilemesini uygula
            db = SessionLocal()
            try:
                u = db.get(User, int(current_user.id))
                if not u:
                    error = "Kullanıcı bulunamadı."
                else:
                    ensure_monthly_renew(u)
                    db.commit()
            finally:
                db.close()

            if not error:
                # PDF'ten metin çıkar
                pages = extract_pdf_text(file)
                page_count = len([p for p in pages if p and len(p) > 0])

                if page_count == 0:
                    error = "PDF'den metin çıkarılamadı."
                else:
                    # Krediyi düş & özetle
                    try:
                        # charge_for_pages aynı kullanıcı üzerinde çalışsın diye
                        db = SessionLocal()
                        try:
                            u = db.get(User, int(current_user.id))
                            # Ücret tahsil
                            charge_for_pages(u, page_count, meta={"pages": page_count})
                            # Özet
                            result = summarize_pages(pages)
                            # Oturumdaki kredi bilgisini tazele
                            db.refresh(u)
                            login_user(U(u))
                            db.commit()
                        finally:
                            db.close()
                    except ValueError:
                        error = "Yetersiz kredi. Lütfen kredi yükleyin."

    return render_template("dashboard.html", result=result, error=error)

# Çalıştır
if __name__ == "__main__":
    app.run(debug=True)
