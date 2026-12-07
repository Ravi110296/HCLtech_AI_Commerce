# HCLtech_AI_Commerce
## Team Contributions

### Person 2 – Database Developer (Sagar)

Responsible for designing and implementing the database architecture of the SecureShield Insurance Marketplace.

**Key Responsibilities:**

- Designed and implemented a PostgreSQL database schema covering customers, family members, insurance plans, quotes, proposals, policies, payments, claims, KYC, underwriting, and AI-related data.
- Developed 23 SQLAlchemy models with appropriate primary keys, foreign keys, relationships, and constraints.
- Configured PostgreSQL connectivity using SQLAlchemy and Psycopg, including centralized database session management.
- Integrated pgvector to support 384-dimensional embeddings and semantic search for the AI-powered policy assistant.
- Developed repository modules for customer management, insurance plans, and quote management.
- Integrated Alembic for database schema versioning and migrations.
- Created reusable seed scripts for four insurance plans and their add-on services.
- Established environment configuration and Git exclusions for secure development.

**Technologies:** Python, PostgreSQL, SQLAlchemy, Psycopg, pgvector, Alembic, Pydantic, Python-dotenv, Git and GitHub.

**Key Deliverables:**
- 23 SQLAlchemy database models
- PostgreSQL database connection and session management
- Three repository modules
- Initial Alembic migration
- Insurance plan and add-on seed data
- Vector database integration for AI-powered RAG workflows
