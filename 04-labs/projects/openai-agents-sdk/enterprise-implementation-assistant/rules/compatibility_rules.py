
from models import CheckResult, CheckStatus, TargetEnvironment


# 第一版实验基准：
# Ubuntu 24.04 + Python 3.12
KNOWN_ENVIRONMENT_RULES = {
    ("ubuntu", "24.04", "python", "3.12"): {
        "status": CheckStatus.VERIFIED,
        "evidence": (
            "Matched the project's explicitly defined "
            "experimental baseline."
        ),
    }
}


def check_runtime_compatibility(
    environment: TargetEnvironment,
) -> CheckResult:

    os_name = (environment.os_name or "").strip().lower()
    os_version = (environment.os_version or "").strip()
    runtime_name = (environment.runtime_name or "").strip().lower()
    runtime_version = (environment.runtime_version or "").strip()

    actual_value = (
        f"{os_name or 'unknown'} {os_version or 'unknown'} / "
        f"{runtime_name or 'unknown'} {runtime_version or 'unknown'}"
    )

    if not all([os_name, os_version, runtime_name, runtime_version]):
        return CheckResult(
            check_name="runtime_compatibility",
            status=CheckStatus.UNVERIFIED,
            actual_value=actual_value,
            expected_condition="All OS and runtime fields must be provided.",
            evidence="Insufficient environment information.",
        )

    key = (os_name, os_version, runtime_name, runtime_version)
    rule = KNOWN_ENVIRONMENT_RULES.get(key)

    if rule is None:
        return CheckResult(
            check_name="runtime_compatibility",
            status=CheckStatus.UNVERIFIED,
            actual_value=actual_value,
            expected_condition=(
                "The environment must match a configured "
                "experimental compatibility rule."
            ),
            evidence="No matching rule exists in the current rule set.",
        )

    return CheckResult(
        check_name="runtime_compatibility",
        status=rule["status"],
        actual_value=actual_value,
        expected_condition="Ubuntu 24.04 with Python 3.12.",
        evidence=rule["evidence"],
    )
