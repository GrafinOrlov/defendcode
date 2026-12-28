import ast
import operator


MAX_SOURCE = 3000


class LabError(ValueError):
    pass


COMPARISONS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

ALLOWED = {
    ast.Constant, ast.Name, ast.Load, ast.Tuple,
    ast.Call, ast.BinOp, ast.Add,
    ast.BoolOp, ast.And, ast.Or,
    ast.UnaryOp, ast.Not, ast.Compare, ast.IfExp,
    *COMPARISONS,
}


def prepare(source, params, helpers):
    if len(source) > MAX_SOURCE:
        raise LabError('Код слишком длинный.')

    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        raise LabError('Проверьте синтаксис Python.') from None

    if len(tree.body) != 1 or not isinstance(
        tree.body[0], ast.FunctionDef
    ):
        raise LabError('Нужна только одна функция solve.')

    fn = tree.body[0]
    args = fn.args

    if (
        fn.name != 'solve'
        or fn.decorator_list or fn.returns
        or getattr(fn, 'type_params', [])
        or args.posonlyargs or args.kwonlyargs
        or args.vararg or args.kwarg or args.defaults
        or any(arg.annotation for arg in args.args)
        or tuple(arg.arg for arg in args.args) != params
    ):
        raise LabError('Сохраните исходную сигнатуру solve.')

    if (
        len(fn.body) != 1
        or not isinstance(fn.body[0], ast.Return)
        or fn.body[0].value is None
    ):
        raise LabError('В функции нужен один return с выражением.')

    expression = fn.body[0].value
    nodes = list(ast.walk(expression))

    if len(nodes) > 120:
        raise LabError('Выражение слишком сложное.')

    if sum(isinstance(n, ast.Call) for n in nodes) > 1:
        raise LabError('Разрешён только один вызов учебной функции.')

    for node in nodes:
        if type(node) not in ALLOWED:
            raise LabError('Эта конструкция не разрешена.')

        if isinstance(node, ast.Name):
            if node.id not in params and node.id not in helpers:
                raise LabError('Недопустимое имя.')

        if isinstance(node, ast.Call):
            if (
                not isinstance(node.func, ast.Name)
                or node.func.id not in helpers
                or node.keywords or len(node.args) > 3
            ):
                raise LabError('Недопустимый вызов функции.')

        if isinstance(node, ast.Tuple) and len(node.elts) > 4:
            raise LabError('Кортеж слишком большой.')

        if isinstance(node, ast.Constant):
            v = node.value

            if (
                type(v) not in (str, int, bool, type(None))
                or (type(v) is str and len(v) > 256)
                or (type(v) is int and abs(v) > 10000)
            ):
                raise LabError('Недопустимая константа.')

    return expression


def evaluate(node, env, helpers):
    def run(child):
        return evaluate(child, env, helpers)

    if isinstance(node, ast.Constant):
        return node.value

    if isinstance(node, ast.Name):
        return env[node.id]

    if isinstance(node, ast.Tuple):
        return tuple(run(item) for item in node.elts)

    if isinstance(node, ast.Call):
        return helpers[node.func.id](
            *(run(arg) for arg in node.args)
        )

    if isinstance(node, ast.BinOp):
        left, right = run(node.left), run(node.right)

        if type(left) is not str or type(right) is not str:
            raise LabError('Сложение разрешено только для строк.')

        if len(left) + len(right) > 1024:
            raise LabError('Строка слишком длинная.')

        return left + right

    if isinstance(node, ast.UnaryOp):
        return not run(node.operand)

    if isinstance(node, ast.IfExp):
        return run(node.body if run(node.test) else node.orelse)

    if isinstance(node, ast.BoolOp):
        for item in node.values[:-1]:
            value = run(item)

            if isinstance(node.op, ast.And) and not value:
                return value

            if isinstance(node.op, ast.Or) and value:
                return value

        return run(node.values[-1])

    if isinstance(node, ast.Compare):
        left = run(node.left)

        for op, right_node in zip(
            node.ops, node.comparators
        ):
            right = run(right_node)

            if not COMPARISONS[type(op)](left, right):
                return False

            left = right

        return True

    raise LabError('Недопустимая операция.')


def grade(lab, source):
    try:
        expression = prepare(
            source, lab.params, lab.helpers
        )

    except LabError as exc:
        return [{
            'group': 'syntax',
            'label': str(exc),
            'passed': False,
        }]

    results = [{
        'group': 'syntax',
        'label': 'Синтаксис и допустимые конструкции',
        'passed': True,
    }]

    for case in lab.cases:
        try:
            value = evaluate(
                expression,
                dict(zip(lab.params, case.args)),
                lab.helpers,
            )

            passed = bool(case.check(value))

        except (TypeError, ValueError, KeyError, OverflowError):
            passed = False

        results.append({
            'group': case.group,
            'label': case.label,
            'passed': passed,
        })

    return results
