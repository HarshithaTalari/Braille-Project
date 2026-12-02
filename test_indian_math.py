
# Indian Mathematical Braille Sign Converter
# Based on the uploaded Indian Braille mathematics chart

def dots_to_unicode(dots):
    """Convert Braille dot numbers into a Unicode Braille character."""
    value = 0

    for dot in dots:
        value += 1 << (int(dot) - 1)

    return chr(0x2800 + value)


# Indian mathematical signs from your PDF
MATH_SIGNS = {
    "+": "56,235",
    "-": "56,36",
    "×": "56,236",
    "÷": "56,256",
    "=": "56,2356",
    "%": "25,124",
    ".": "46"
}


def convert_math_signs(text):
    result = ""

    for char in text:
        if char in MATH_SIGNS:
            dot_groups = MATH_SIGNS[char].split(",")

            for group in dot_groups:
                result += dots_to_unicode(group)
        else:
            result += char

    return result


# Test mathematical signs
symbols = ["+", "-", "×", "÷", "=", "%", "."]

for symbol in symbols:
    print(symbol, "=", convert_math_signs(symbol))


# Complete expression test
print("\nComplete expression test:")
print(convert_math_signs("5 + 3 = 8"))
# Number to Braille conversion

DIGITS = {
    "0": "⠚",
    "1": "⠁",
    "2": "⠃",
    "3": "⠉",
    "4": "⠙",
    "5": "⠑",
    "6": "⠋",
    "7": "⠛",
    "8": "⠓",
    "9": "⠊"
}


def convert_numbers(text):
    result = ""
    in_number = False

    for char in text:
        if char in DIGITS:
            if not in_number:
                result += "⠼"
                in_number = True

            result += DIGITS[char]
        else:
            result += char
            in_number = False

    return result


# Test number conversion
print("\nNumber conversion test:")
print(convert_numbers("1234567890"))

# Combined mathematical expression conversion

def convert_math_expression(text):
    result = convert_math_signs(text)
    result = convert_numbers(result)
    return result


# Test combined conversion
print("\nCombined mathematical conversion:")
print(convert_math_expression("5 + 3 = 8"))
