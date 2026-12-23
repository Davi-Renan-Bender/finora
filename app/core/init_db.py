from app.core.config import BASE_DIR
from app.core.database import get_db_cursor
from app.services.category_service import seed_default_categories


def init_database() -> tuple[list[str], int]:
    schema_path = BASE_DIR / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")

    with get_db_cursor() as cursor:
        cursor.execute(schema_sql)
        cursor.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
            ORDER BY table_name
            """
        )
        tables = [str(row["table_name"]) for row in cursor.fetchall()]

    seeded_count = seed_default_categories()
    return tables, seeded_count


if __name__ == "__main__":
    tables, seeded_count = init_database()
    print("Banco inicializado com sucesso.")
    print("Tabelas disponíveis:", ", ".join(tables))
    print(f"Categorias padrão disponíveis: {seeded_count}")