-- Cola de publicaciones de la nube (Cloudflare D1).
-- hora, creado y actualizado: milisegundos desde 1970 (UTC).
CREATE TABLE IF NOT EXISTS trabajos (
    id          TEXT PRIMARY KEY,               -- lo pone la laptop (único por publicación y red)
    red         TEXT NOT NULL,                  -- instagram | tiktok
    texto       TEXT,                           -- texto ya adaptado a la red
    opciones    TEXT,                           -- JSON con opciones de la red (p. ej. privacidad de TikTok)
    hora        INTEGER NOT NULL,               -- cuándo publicar
    video       TEXT,                           -- clave del vídeo en R2 (NULL cuando ya se borró)
    estado      TEXT NOT NULL DEFAULT 'pendiente', -- pendiente | publicando | publicado | error | cancelado
    enlace      TEXT,
    error       TEXT,
    notas       TEXT,
    intentos    INTEGER NOT NULL DEFAULT 0,
    simulado    INTEGER NOT NULL DEFAULT 0,
    contenedor  TEXT,                           -- Instagram: id del contenedor mientras se procesa
    creado      INTEGER NOT NULL,
    actualizado INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS trabajos_estado_hora ON trabajos (estado, hora);

-- Tokens de las redes, cifrados con AES-GCM (secreto CIFRADO). Nunca se devuelven por la API.
CREATE TABLE IF NOT EXISTS tokens (
    red         TEXT PRIMARY KEY,
    datos       TEXT NOT NULL,
    actualizado INTEGER NOT NULL
);
