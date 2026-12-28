from nexora.cybersecurity.code_audit import audit_source


def test_audit_flags_fstring_sql_query():
    result = audit_source('cursor.execute(f"SELECT * FROM users WHERE id={user_id}")')
    assert any(item["rule"] == "SQL001" for item in result["findings"])


def test_audit_does_not_flag_parameterized_sql():
    result = audit_source('cursor.execute("SELECT * FROM users WHERE id=?", (user_id,))')
    assert not any(item["rule"] == "SQL001" for item in result["findings"])


def test_audit_flags_shell_true_and_dynamic_execution():
    result = audit_source(
        "import subprocess\nsubprocess.run(command, shell=True)\neval(user_input)"
    )
    rules = {item["rule"] for item in result["findings"]}
    assert "CMD002" in rules
    assert "DYN001" in rules


def test_audit_reports_parse_failure_without_executing_source():
    result = audit_source("def broken(:")
    assert result["parse_ok"] is False
    assert result["summary"]["medium"] == 1
