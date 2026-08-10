# Estrategias de Cobertura con Opciones

Guía práctica orientada a posiciones largas generadas por el bot (CEDEARs / acciones).

**Importante**: Las opciones en Argentina (Rofex / BYMA) tienen liquidez limitada. En IOL podés operar opciones sobre algunas acciones locales y ciertos índices. Para CEDEARs de EE.UU. la cobertura con opciones locales es más difícil; muchas veces se usa el subyacente americano vía cuenta en el exterior o se acepta el riesgo residual.

## 1. Protective Put (Put de protección)
**Objetivo**: Proteger una posición larga contra caídas fuertes.

- Comprás la acción / CEDEAR.
- Comprás un Put OTM o ATM con vencimiento 1-3 meses.
- Costo = prima del put (seguro).
- Si el precio cae fuerte → el put sube de valor y compensa parte de la pérdida.
- Si el precio sube → perdés solo la prima.

**Cuándo usarla con el bot**:  
Cuando el bot da señal de COMPRAR con score alto pero el mercado general está volátil o hay evento de riesgo (elecciones, datos macro, etc.).

**Ejemplo conceptual**:
- Comprás ADBE (o su CEDEAR)
- Comprás Put strike un 5-8% abajo del precio actual.

## 2. Covered Call (Call cubierta)
**Objetivo**: Generar ingreso extra sobre una posición larga que ya tenés.

- Tenés la acción / CEDEAR.
- Vendés un Call OTM (strike 5-10% arriba).
- Cobras la prima.
- Si el precio no supera el strike → te quedás con la prima + la acción.
- Si el precio sube mucho → te ejercen y vendés a un precio más alto (limitás la ganancia pero cobraste prima).

**Cuándo usarla**:  
Cuando el bot recomienda mantener o el score es medio y esperás consolidación / movimiento lateral.

## 3. Collar (Collar de protección)
**Objetivo**: Cobertura casi a costo cero o muy bajo.

- Comprás la acción.
- Comprás Put OTM (protección).
- Vendés Call OTM (financia el put).
- Resultado: rango de ganancia/pérdida limitado.

Muy útil cuando querés dormir tranquilo con una posición del bot de medio/largo plazo.

## 4. Put Spread bajista (para cobertura parcial más barata)
En lugar de comprar un put solo, comprás un put y vendés otro put de strike más bajo.  
Reduce el costo de la cobertura a cambio de limitar la protección máxima.

## 5. Consideraciones prácticas para Argentina / IOL

- Liquidez: Priorizá opciones sobre acciones del Merval con buen open interest (GGAL, YPFD, PAMP, etc.).
- Para CEDEARs americanos puros la cobertura perfecta suele requerir cuenta en EE.UU. o aceptar cobertura imperfecta (beta hedging con futuros Rofex o con opciones de índice).
- Costos: comisiones + spread bid-ask pueden ser altos. Calculá siempre el costo total de la cobertura vs el capital protegido.
- Vencimientos: preferí vencimientos de al menos 30-45 días para no sufrir tanto el decay (theta).
- Delta: un put con delta -0.30 a -0.40 suele dar buena relación costo/protección.

## 6. Regla simple de uso con el bot

1. Bot da señal **COMPRAR (Alta convicción)** → entrar + evaluar Protective Put o Collar.
2. Bot da señal **COMPRAR con precaución** → posición más chica + Covered Call si ya tenés papel.
3. Score cae debajo de 5 o se activa salida técnica → cerrar cobertura junto con la posición.

## 7. Riesgos de las coberturas
- Costo de oportunidad (si el mercado sube mucho perdés la prima).
- Liquidez insuficiente → no podés salir a buen precio.
- Cambio de volatilidad implícita (IV crush después de eventos).
- Margen y requisitos de garantía en algunas estrategias.

---

**Recomendación**: Empezá solo con Protective Put y Covered Call en tamaños chicos. Llevá registro de cuánto te costó cada cobertura y cuánto protegió realmente.

Esto es material educativo. No constituye asesoramiento financiero ni de inversión.
