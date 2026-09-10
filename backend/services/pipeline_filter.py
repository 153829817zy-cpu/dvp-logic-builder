"""规则构建流水线的流转门禁。"""


def split_next_step_checks(parsed_checks: list[dict]) -> tuple[list[dict], list[dict]]:
    """将需人工完善的规则留在当前步骤，只有可自动规则进入下一步骤。

    这里以解析器的 ``needs_manual`` 标记为唯一依据：不能因规则类型而猜测，
    也不能把待完善规则伪装成 RDMP 的 ``skipped`` 结果。
    """
    executable, pending_manual = [], []
    for check in parsed_checks:
        (pending_manual if check.get('needs_manual') else executable).append(check)
    return executable, pending_manual
