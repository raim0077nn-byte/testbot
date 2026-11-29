# Test Bot (Telegram Mini App + boshqaruv paneli)

Talabalar testni Telegram ichidagi Mini App'da topshiradi (`/app`), admin esa panelda (`/`) boshqaradi.

## Ma'lumotlar bazasi
PostgreSQL ishlatiladi. Docker Compose avtomatik ravishda PostgreSQL konteynerini ishga tushiradi.

## Docker bilan
1. `cp .env.example .env` va to'ldiring (BOT_TOKEN, ADMIN_PASSWORD, ADMIN_IDS, WEBAPP_URL, DOMAIN, DB_PASSWORD).
2. Domeningiz serverga yo'nalgan bo'lsa (https avtomatik): `docker compose --profile https up -d --build`
   Domen bo'lmasa: `docker compose up -d --build`, so'ng `cloudflared tunnel --url http://localhost:8000` bergan https manzilni `WEBAPP_URL` ga yozing va `docker compose up -d` qiling.
3. Panel: `WEBAPP_URL` (parol = ADMIN_PASSWORD) yoki botda `/admin`. Bank (.docx) yuklang.
4. Botda `/start` -> "Testni ochish". Ma'lumotlar PostgreSQL bazasida saqlanadi.

WEBAPP_URL https bo'lmasa, bot testni chat ichida (tugmalar bilan) o'tkazadi.

Talaba o'z .docx faylini Mini App ichida yuklaydi, savollar sonini o'zi tanlaydi (slayder, 10/20/35/50/hammasi yoki raqam kiritadi). Yuklangan fayl faqat shu talabaga ko'rinadi (20 tagacha).

Botga .docx yuborilsa, u ham yuboruvchining shaxsiy testiga aylanadi va Mini App ichida chiqadi (WEBAPP_URL https bo'lsa "Testni boshlash" tugmasi to'g'ridan-to'g'ri shu testni ochadi).

## Database sozlamalari
`.env` faylida PostgreSQL sozlamalari:
- `DB_HOST=postgres` (Docker ichida)
- `DB_PORT=5432`
- `DB_NAME=testbot`
- `DB_USER=postgres`
- `DB_PASSWORD=your_secure_password`
