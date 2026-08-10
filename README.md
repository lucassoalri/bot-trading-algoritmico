# Bot Algorítmico de Trading

Dos formas de usarlo:

| Versión | Archivo | Uso |
|---------|---------|-----|
| **Página web** | `app_web.py` | Dashboard visual en el navegador + auto-refresh cada 5 min |
| **CMD / terminal** | `bot_algoritmico_10min.py` | Loop automático cada 10 min + alertas por Gmail |

Ambas analizan ~100 acciones, calculan **fiabilidad** (técnico 40% + fundamental 30% + catalizadores 30%), eligen el **Top 20** con score >= 8 y clasifican acciones **populares/trending**.

---

## Instalación (común a ambas)

```bash
pip install pandas numpy yfinance pandas-ta python-dotenv rich requests streamlit streamlit-autorefresh curl_cffi
```

---

## 1) Versión PÁGINA WEB

```bash
streamlit run app_web.py
```

Se abre en el navegador -> http://localhost:8501

**Qué incluye**
- Auto-refresh cada **5 minutos** (checkbox en el lateral)
- Botón "Ejecutar scan ahora"
- Top 20 por fiabilidad
- Trending clasificado (HOT, MOMENTUM, etc.)
- VIX, Fear & Greed, riesgo macro
- Ajuste de umbral y workers desde el panel

**Si ves errores Invalid Crumb / Unauthorized**
1. Baja workers a 2-3
2. Espera unos minutos
3. Opcional: borra la cache de yfinance (~/.cache/py-yfinance)

---

## 2) Versión CMD (terminal)

### Configurar email (opcional)

Copia `.env.example` a `.env` y completa:

```env
GMAIL_USER=tuemail@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
TO_EMAIL=tuemail@gmail.com
```

(Usa una App Password de Google si tienes 2FA.)

### Ejecutar

```bash
python bot_algoritmico_10min.py
```

**Qué hace**
- Analiza el universo cada **10 minutos**
- Muestra tablas en consola
- Envía mails solo cuando hay alertas relevantes
- Guarda estado en `bot_state.json`
- Ctrl+C para detener

---

## Archivos

| Archivo | Descripción |
|---------|-------------|
| `app_web.py` | Dashboard web (Streamlit) |
| `bot_algoritmico_10min.py` | Bot CMD / loop + Gmail |
| `bot_gmail_15min_undervalued.py` | Version anterior |
| `estrategias_cobertura_opciones.md` | Guia de coberturas |
| `.env.example` | Plantilla de credenciales |

---

## Score de fiabilidad

Fiabilidad = 0.40 x Tecnico + 0.30 x Fundamental + 0.30 x Catalizadores

Solo entran al Top 20 las que tienen fiabilidad >= 8.0.

---

## Advertencia

Esto NO es consejo financiero. Solo analisis automatizado. Opera bajo tu propio criterio y riesgo.
