"""allow local rule-based assistant turns"""

from alembic import op

revision = "ab71ca8e1042"
down_revision = "9d4e7a2c6b10"
constraint = "ck_assistant_turns_provider"
original = "provider_kind IN ('ollama', 'llama_cpp', 'hosted', 'fake')"


def replace_check(condition):
    op.drop_constraint(constraint, "assistant_turns", type_="check")
    op.create_check_constraint(constraint, "assistant_turns", condition)


def upgrade():
    replace_check(original + " OR provider_kind = 'rules'")


def downgrade():
    # Preserve messages and the local engine label in model_name.
    op.execute("UPDATE assistant_turns SET provider_kind='fake' WHERE provider_kind='rules'")
    replace_check(original)
