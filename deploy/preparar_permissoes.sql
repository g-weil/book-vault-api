-- Executar como bookvault_admin no banco NOVO book_vault antes da restauração.
-- Não redefine senhas nem remove dados. Se o papel já existe, parar e revisar.
BEGIN;
CREATE ROLE bookvault_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE book_vault FROM PUBLIC;
GRANT CONNECT ON DATABASE book_vault TO bookvault_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO bookvault_app;
COMMIT;
