# Archive: Project Phoenix

The first version of this repo: a learning project to design an enterprise FAQ chatbot with
Dialogflow CX, Spring Boot and PostgreSQL. It reached the design stage (15 docs, 5 ADRs, a
development journal) and a Spring Boot skeleton with a health endpoint.

It was replaced by **FieldVoice** (see the root README and [docs/architecture.md](../../docs/architecture.md)).
Kept here for history and learning notes; nothing in FieldVoice depends on it.

- `backend/`: Spring Boot 4 / Java 21 skeleton. The DB password is read from `DB_PASSWORD`.
- `docs/`: problem statement, requirements, architecture, API and DB design, ADR-001 to ADR-005.
