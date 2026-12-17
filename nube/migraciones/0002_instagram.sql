-- Para bases creadas con la primera versión de schema.sql.
ALTER TABLE trabajos ADD COLUMN contenedor TEXT;
CREATE TABLE IF NOT EXISTS tokens (
    red         TEXT PRIMARY KEY,
    datos       TEXT NOT NULL,
    actualizado INTEGER NOT NULL
);
