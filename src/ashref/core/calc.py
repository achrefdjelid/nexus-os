"""Calculator engine: a small recursive-descent evaluator. No eval(), bounded cost, exact decimals where possible."""
from __future__ import annotations

import math
import re
from decimal import Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext

TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|([A-Za-zπ√]+)|(\*\*|[-+*/^%()!,]))")
CONSTANTS = {"pi": Decimal("3.1415926535897932384626433832795029"), "e": Decimal("2.7182818284590452353602874713526625")}
CONSTANTS["π"] = CONSTANTS["pi"]


class CalcError(ValueError):
    pass


def _f(fn):
    def wrapped(x: Decimal) -> Decimal:
        return Decimal(repr(fn(float(x))))
    return wrapped


def _angle(fn, degrees):
    return _f((lambda x: round(fn(math.radians(x)), 15)) if degrees else fn)


def _tan(degrees):
    def fn(x):
        r = math.radians(x) if degrees else x
        if abs(math.cos(r)) < 1e-15:
            raise CalcError("Undefined result")
        return round(math.tan(r), 14)
    return _f(fn)


def functions(degrees: bool) -> dict:
    inv = (lambda fn: _f(lambda x: math.degrees(fn(x)))) if degrees else _f
    return {"sqrt": Decimal.sqrt, "√": Decimal.sqrt, "abs": abs, "ln": Decimal.ln, "log": Decimal.log10,
            "exp": Decimal.exp, "sin": _angle(math.sin, degrees), "cos": _angle(math.cos, degrees),
            "tan": _tan(degrees), "asin": inv(math.asin), "acos": inv(math.acos), "atan": inv(math.atan),
            "floor": lambda x: Decimal(math.floor(x)), "ceil": lambda x: Decimal(math.ceil(x)),
            "round": lambda x: Decimal(round(x))}


class _Parser:
    def __init__(self, text: str, degrees: bool, ans: Decimal):
        text = text.replace("×", "*").replace("÷", "/").replace("−", "-").strip()
        if len(text) > 500:
            raise CalcError("Expression is too long")
        self.tokens: list[str] = []
        pos = 0
        while pos < len(text):
            m = TOKEN.match(text, pos)
            if not m:
                raise CalcError(f"Unexpected “{text[pos]}”")
            self.tokens.append(m.group(1) or m.group(2) or m.group(3))
            pos = m.end()
        self.i = 0
        self.depth = 0
        self.fns = functions(degrees)
        self.names = CONSTANTS | {"ans": ans}

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self, *options):
        if self.peek() in options:
            self.i += 1
            return self.tokens[self.i - 1]
        return None

    def parse(self) -> Decimal:
        if not self.tokens:
            raise CalcError("Nothing to calculate")
        value = self.sum()
        if self.peek() is not None:
            raise CalcError(f"Unexpected “{self.peek()}”")
        return value

    def sum(self):
        self.depth += 1
        if self.depth > 60:
            raise CalcError("Too many nested parentheses")
        value = self.product()
        while op := self.take("+", "-"):
            rhs = self.product()
            value = value + rhs if op == "+" else value - rhs
        self.depth -= 1
        return value

    def product(self):
        value = self.unary()
        while True:
            if op := self.take("*", "/"):
                rhs = self.unary()
                value = value * rhs if op == "*" else value / rhs
            elif (t := self.peek()) and (t == "(" or t[0].isalpha() or t[0] == "√"):
                value = value * self.unary()  # implicit multiplication: 2pi, 3(4+1)
            else:
                return value

    def unary(self):
        if self.take("-"):
            return -self.unary()
        if self.take("+"):
            return self.unary()
        return self.power()

    def power(self):
        base = self.postfix()
        if self.take("^", "**"):
            exponent = self.unary()
            if abs(exponent) > 100000:
                raise CalcError("Exponent is too large")
            return base ** exponent
        return base

    def postfix(self):
        value = self.atom()
        while op := self.take("!", "%"):
            if op == "%":
                value /= 100
            else:
                if value != value.to_integral_value() or not 0 <= value <= 1000:
                    raise CalcError("Factorials need a whole number from 0 to 1000")
                value = Decimal(math.factorial(int(value)))
        return value

    def atom(self):
        token = self.peek()
        if token is None:
            raise CalcError("The expression is incomplete")
        self.i += 1
        if token[0].isdigit() or token[0] == ".":
            return Decimal(token)
        if token == "(":
            value = self.sum()
            if not self.take(")") and self.peek() is not None:
                raise CalcError("Missing “)”")
            return value
        name = token.lower()
        if name in self.fns:
            if self.take("("):
                arg = self.sum()
                if not self.take(")") and self.peek() is not None:
                    raise CalcError("Missing “)”")
            else:
                arg = self.power()
            return Decimal(self.fns[name](arg))
        if name in self.names:
            return self.names[name]
        raise CalcError(f"Unknown name “{token}”" if token[0].isalpha() else f"Unexpected “{token}”")


def evaluate(text: str, degrees: bool = True, ans: Decimal = Decimal(0)) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 34
        ctx.Emax, ctx.Emin = 999999, -999999
        try:
            value = +_Parser(text, degrees, ans).parse()
            if not value.is_finite():
                raise CalcError("Undefined result")
            return value
        except (DivisionByZero, ZeroDivisionError):
            raise CalcError("Can't divide by zero") from None
        except Overflow:
            raise CalcError("The result is too large") from None
        except (InvalidOperation, ValueError, OverflowError) as e:
            raise e if isinstance(e, CalcError) else CalcError("Undefined result") from None


def pretty(value: Decimal, digits: int = 14) -> str:
    with localcontext() as ctx:
        ctx.prec = digits
        value = +value
        if value == 0:
            return "0"
        if -7 <= value.adjusted() < 15:
            text = f"{value:f}"
            return text.rstrip("0").rstrip(".") if "." in text else text
        mantissa, _, exp = f"{value.normalize():E}".partition("E")
        return f"{mantissa}e{int(exp)}"
