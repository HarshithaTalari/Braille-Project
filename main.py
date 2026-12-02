
from backend.document_layout import (
    extract_pdf_structured_layout,
    extract_docx_layout,
    extract_image_layout,
    extract_txt_layout
)

import base64
import io
import json
import re
import subprocess
import urllib.request

from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
import pytesseract
import fitz
from docx import Document


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# PATHS
# --------------------------------------------------

LOU_TRANSLATE = "/opt/homebrew/bin/lou_translate"

UNICODE_DISPLAY = '/Users/honeytalari/Desktop/testing/math_tables/indian-unicode.dis'

FRACTION_TABLE = (
    "/Users/honeytalari/Desktop/testing/"
    "math_tables/fraction-test.ctb"
)

TEXT_AI_URL = "http://127.0.0.1:8080/v1/chat/completions"
VISION_AI_URL = "http://127.0.0.1:8081/v1/chat/completions"


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Braille Generator Backend is running"
    }


# --------------------------------------------------
# IMAGE UPLOAD AND OCR
# --------------------------------------------------

@app.post("/upload-image")
async def upload_image(file: UploadFile = File(...)):

    allowed_types = (
        "image/jpeg",
        "image/png",
    )

    if file.content_type not in allowed_types:
        return {
            "error": "Please upload a JPG or PNG image."
        }

    try:
        image_bytes = await file.read()

        if not image_bytes:
            return {
                "error": "The uploaded image is empty."
            }

        image = Image.open(io.BytesIO(image_bytes))
        image.verify()

        image = Image.open(
            io.BytesIO(image_bytes)
        ).convert("RGB")

        extracted_text = pytesseract.image_to_string(
            image
        ).strip()

        if not extracted_text:
            return {
                "error": "No text was detected. Try a clearer photo."
            }

        return {
            "filename": file.filename,
            "text": extracted_text,
            "layout": extract_image_layout(image),
            "message": "Text extracted from the image successfully."
        }

    except Exception as e:
        print("Image OCR error:", repr(e))

        return {
            "error": "Could not read this image. Please try another JPG or PNG."
        }


# --------------------------------------------------
# PDF TEXT CLEANING
# --------------------------------------------------

def clean_pdf_text(text):

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    lines = text.split("\n")

    output = []
    current_paragraph = []

    def flush_paragraph():
        if current_paragraph:
            output.append("\n".join(current_paragraph))
            current_paragraph.clear()

    for line in lines:

        line = line.strip()

        if not line:
            flush_paragraph()

            if output and output[-1] != "":
                output.append("")

            continue

        if re.match(r"^\d+\.\s", line):
            flush_paragraph()
            output.append(line)
            continue

        if line.startswith("•"):
            flush_paragraph()
            output.append(line)
            continue

        if line.startswith("- ") or line.startswith("* "):
            flush_paragraph()
            output.append(line)
            continue

        if re.match(
            r"^\d+(?:\.\d+)?(?:\s*[a-zA-Z]+)?$",
            line
        ):
            flush_paragraph()
            output.append(line)
            continue

        if (
            "=" in line
            or "%" in line
            or "@" in line
            or " & " in line
            or "°" in line
        ):
            flush_paragraph()
            output.append(line)
            continue

        current_paragraph.append(line)

    flush_paragraph()

    cleaned_output = []
    previous_blank = False

    for line in output:

        if line == "":
            if not previous_blank:
                cleaned_output.append("")

            previous_blank = True

        else:
            cleaned_output.append(line)
            previous_blank = False

    return "\n".join(cleaned_output).strip()


# --------------------------------------------------
# LOCAL VISION AI
# --------------------------------------------------

def describe_pdf_image(image_bytes):

    image = Image.open(
        io.BytesIO(image_bytes)
    ).convert("RGB")

    image.thumbnail((1280, 1280))

    image_buffer = io.BytesIO()

    image.save(
        image_buffer,
        format="JPEG",
        quality=85
    )

    encoded_image = base64.b64encode(
        image_buffer.getvalue()
    ).decode("utf-8")

    payload = {
        "model": "SmolVLM-500M-Instruct-Q8_0.gguf",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Describe this image clearly and accurately "
                            "for a visually impaired student. Include "
                            "important objects, labels, diagrams, and "
                            "visible text. Do not guess missing details."
                        )
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": (
                                "data:image/jpeg;base64,"
                                + encoded_image
                            )
                        }
                    }
                ]
            }
        ],
        "temperature": 0.2,
        "max_tokens": 250
    }

    request = urllib.request.Request(
        VISION_AI_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        request,
        timeout=120
    ) as response:

        result = json.loads(
            response.read().decode("utf-8")
        )

    return (
        result["choices"][0]["message"]["content"].strip()
    )


# --------------------------------------------------
# PDF UPLOAD
# --------------------------------------------------

@app.post("/upload-pdf")
async def upload_pdf(file: UploadFile = File(...)):

    pdf_bytes = await file.read()

    if not pdf_bytes:
        return {
            "filename": file.filename,
            "text": "The PDF is empty."
        }

    try:
        document = fitz.open(
            stream=pdf_bytes,
            filetype="pdf"
        )

        all_pages = []
        document_layout = []
        image_count = 0

        try:
            for page_number, page in enumerate(
                document,
                start=1
            ):

                blocks = page.get_text(
                    "dict",
                    sort=True
                ).get("blocks", [])

                page_content = []

                document_layout.append({
                    "type": "page",
                    "page_number": page_number,
                    "items": extract_pdf_structured_layout(page)
                })

                for block in blocks:

                    if block.get("type") == 0:

                        block_text = "\n".join(
                            "".join(
                                span.get("text", "")
                                for span in line.get("spans", [])
                            )
                            for line in block.get("lines", [])
                        ).strip()

                        if block_text:
                            page_content.append(block_text)

                    elif (
                        block.get("type") == 1
                        and block.get("image")
                    ):

                        image_count += 1

                        try:
                            description = describe_pdf_image(
                                block["image"]
                            )

                            if not description:
                                description = (
                                    "No description was returned."
                                )

                        except Exception as error:

                            print(
                                f"Image {image_count} on page "
                                f"{page_number} could not be described:",
                                repr(error)
                            )

                            description = (
                                "Image description is temporarily unavailable."
                            )

                        page_content.append(
                            f"[Image {image_count} Description]:\n"
                            f"{description}"
                        )

                all_pages.append(
                    "\n\n".join(page_content)
                )

        finally:
            document.close()

        extracted_text = clean_pdf_text(
            "\n\n".join(all_pages)
        )

        return {
            "filename": file.filename,
            "text": extracted_text,
            "image_count": image_count,
            "layout": document_layout
        }

    except Exception as e:
        print("PDF upload error:", repr(e))

        return {
            "error": "Could not process this PDF."
        }


# --------------------------------------------------
# DOCX UPLOAD
# --------------------------------------------------

@app.post("/upload-docx")
async def upload_docx(file: UploadFile = File(...)):

    try:
        docx_bytes = await file.read()

        if not docx_bytes:
            return {
                "error": "The DOCX file is empty."
            }

        document = Document(
            io.BytesIO(docx_bytes)
        )

        extracted_text = "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
        )

        return {
            "filename": file.filename,
            "text": extracted_text,
            "layout": extract_docx_layout(document)
        }

    except Exception as e:
        print("DOCX upload error:", repr(e))

        return {
            "error": "Could not process this DOCX file."
        }


# --------------------------------------------------
# LOCAL TEXT AI PROCESSING
# --------------------------------------------------


def preserve_ai_layout(original, processed):
    original_lines = original.split("\n")
    processed_lines = processed.split("\n")

    if len(original_lines) != len(processed_lines):
        return original

    result = []

    for old, new in zip(original_lines, processed_lines):

        if not old.strip():
            if new.strip():
                return original

            result.append(old)
            continue

        if not new.strip():
            return original

        # Preserve lines containing column spacing or tabs.
        if re.search(r"\S[ \t]{2,}\S", old) or "\t" in old:
            result.append(old)
            continue

        # Preserve original indentation.
        indent = old[:len(old) - len(old.lstrip(" \t"))]

        result.append(indent + new.strip())

    return "\n".join(result)


@app.post("/process-text")
async def process_text(data: dict):

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():
        return {
            "error": "No text provided"
        }

    payload = {
        "messages": [
            {
                "role": "system",
                "content": (
                    "Prepare educational text for visually impaired "
                    "students. Fix obvious spacing and formatting issues. "
                    "Preserve the original meaning, paragraphs, numbers, "
                    "equations, symbols, and lists. Do not summarize or "
                    "remove information. Return only the processed text."
                    " Preserve every original line break, "
                    "blank line, indentation and column spacing. "
                    "Do not merge, split or reorder lines. "
                    "Do not invent missing words or numbers."
                )
            },
            {
                "role": "user",
                "content": text
            }
        ],
        "temperature": 0.1,
        "max_tokens": 2048
    }

    request = urllib.request.Request(
        TEXT_AI_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=120
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        processed_text = (
            result["choices"][0]["message"]["content"].strip()
        )

        return {
            "text": preserve_ai_layout(text, processed_text),
            "message": "Text processed using the local AI model."
        }

    except Exception as e:
        print("Local AI processing error:", repr(e))

        return {
            "error": (
                "Local AI is unavailable. Check that the AI server "
                "is running on port 8080, then try again."
            )
        }


# --------------------------------------------------
# ENGLISH BRAILLE TRANSLATION
# --------------------------------------------------

@app.post("/translate-braille")
async def translate_braille(data: dict):

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():
        return {
            "error": "No text provided"
        }

    try:
        result = subprocess.run(
            [
                LOU_TRANSLATE,
                "-f",
                "-d",
                "unicode.dis",
                "en-us-g2.ctb",
            ],
            input=text + "\n",
            text=True,
            capture_output=True,
            timeout=30
        )

        print("INPUT TEXT:", repr(text))
        print("LIBLOUIS OUTPUT:", repr(result.stdout))
        print("ERROR OUTPUT:", repr(result.stderr))
        print("RETURN CODE:", result.returncode)

        if result.returncode != 0:
            return {
                "error": "Braille translation failed. Check backend terminal."
            }

        output = result.stdout.strip()

        if not output:
            return {
                "error": "Translator returned blank output."
            }

        return {
            "text": output,
            "message": "Text translated using Liblouis English Grade 2."
        }

    except Exception as e:
        print("Translation error:", repr(e))

        return {
            "error": "Could not run the Braille translator."
        }


# --------------------------------------------------
# INDIAN BRAILLE MATHEMATICS TRANSLATION
# --------------------------------------------------


def prepare_math_fractions(text):
    """Prepare fractions, scripts and basic Indian Braille radicals."""

    # Normalize Unicode mathematical scripts
    superscript_map = str.maketrans(
        "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ",
        "0123456789+-ni"
    )

    subscript_map = str.maketrans(
        "₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
        "0123456789aehijklmnoprstuvx"
    )

    text = re.sub(
        r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿⁱ]+",
        lambda m: "^(" + m.group().translate(superscript_map) + ")",
        text
    )

    text = re.sub(
        r"[₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ]+",
        lambda m: "_{" + m.group().translate(subscript_map) + "}",
        text
    )

    # Normalize Unicode fractions
    unicode_fractions = {
        "¼": "1/4",
        "½": "1/2",
        "¾": "3/4",
        "⅐": "1/7",
        "⅑": "1/9",
        "⅒": "1/10",
        "⅓": "1/3",
        "⅔": "2/3",
        "⅕": "1/5",
        "⅖": "2/5",
        "⅗": "3/5",
        "⅘": "4/5",
        "⅙": "1/6",
        "⅚": "5/6",
        "⅛": "1/8",
        "⅜": "3/8",
        "⅝": "5/8",
        "⅞": "7/8",
        "↉": "0/3",
    }

    text = re.sub(
        r"(?<=\d)(?=[" + "".join(unicode_fractions) + r"])",
        " ",
        text
    )

    for symbol, fraction in unicode_fractions.items():
        text = text.replace(symbol, fraction)

    text = text.replace("⁄", "/")

    # Same-level diagonal fractions with explicit spacing
    text = re.sub(
        r"[ \t]+/[ \t]+",
        "\ue002",
        text
    )

    # Preserve same-level slashes in numerical dates
    text = re.sub(
        r"(?<![\w/])\d+(?:/\d+){2,}(?![\w/])",
        lambda m: m.group().replace("/", "\ue002"),
        text
    )

    # Convert ordinary nested slash fractions
    def normalize_nested_slashes(expression):
        operand = r"(?:\([^()]+\)|\d+|\uE015\d+\uE016)"

        stored = []

        def replace_nested(match):
            left, right = match.groups()

            if "/" not in left and "/" not in right and "\ue015" not in left + right:
                return match.group(0)

            def unwrap(value):
                if value.startswith("(") and value.endswith(")"):
                    return value[1:-1]
                return value

            value = (
                r"\frac{" + unwrap(left)
                + "}{" + unwrap(right) + "}"
            )

            stored.append(value)
            return "\ue015" + str(len(stored) - 1) + "\ue016"

        for _ in range(10):
            updated = re.sub(
                "(" + operand + r")\s*/\s*(" + operand + ")",
                replace_nested,
                expression
            )

            if updated == expression:
                break

            expression = updated

        for i in reversed(range(len(stored))):
            expression = expression.replace(
                "\ue015" + str(i) + "\ue016",
                stored[i]
            )

        return expression

    text = normalize_nested_slashes(text)

    # Remaining algebraic slashes are same-level separators.
    text = re.sub(
        r"(?<=[A-Za-z)])/(?!\d*\s*/)|/(?=[A-Za-z(])",
        "\ue002",
        text
    )

    # Recursive structured fractions
    def read_group(expression, start):
        if start >= len(expression) or expression[start] != "{":
            raise ValueError("Expected fraction group")

        depth = 1
        end = start + 1

        while end < len(expression):
            if expression[end] == "{":
                depth += 1
            elif expression[end] == "}":
                depth -= 1
                if depth == 0:
                    return expression[start + 1:end], end + 1
            end += 1

        raise ValueError("Unclosed fraction group")

    def process_fractions(expression):
        output = []
        expression = re.sub(
            r"(?<![\w./])(\d+)/(\d+)(?![\w./])",
            lambda m: "\ue000" + m.group(1)
            + "\ue002" + m.group(2) + "\ue001",
            expression
        )

        highest_level = 1 if "\ue000" in expression else 0
        i = 0

        while i < len(expression):
            if expression.startswith(r"\frac{", i):
                numerator, j = read_group(expression, i + 5)
                denominator, j = read_group(expression, j)

                numerator, n_level = process_fractions(numerator)
                denominator, d_level = process_fractions(denominator)

                level = 1 + max(n_level, d_level)

                indicators = {
                    1: ("\ue000", "\ue003", "\ue001"),
                    2: ("\ue00e", "\ue010", "\ue00f"),
                    3: ("\ue012", "\ue014", "\ue013"),
                }

                if level > 3:
                    raise ValueError("Fraction nesting exceeds supported levels")

                opening, separator, closing = indicators[level]

                output.append(
                    opening + numerator + separator
                    + denominator + closing
                )

                highest_level = max(highest_level, level)
                i = j
            else:
                output.append(expression[i])
                i += 1

        return "".join(output), highest_level

    text, _ = process_fractions(text)

    # Fractions
    text = re.sub(
        r"(?<![\w./])(\d+)/(\d+)(?![\w./])",
        lambda m: "\ue000" + m.group(1) + "\ue002"
                  + m.group(2) + "\ue001",
        text
    )

    # Suppress letter indicators in same-level algebraic fractions
    def same_level_letters(match):
        value = match.group()

        return "".join(
            chr(0xE100 + ord(c) - ord("a"))
            if "a" <= c <= "z"
            else chr(0xE120 + ord(c) - ord("A"))
            if "A" <= c <= "Z"
            else c
            for c in value
        )

    operand = r"(?:\([^()\r\n\uE000-\uE01F]+\)|[A-Za-z]|\d+)"

    text = re.sub(
        r"(?<![A-Za-z0-9\uE000-\uE01F])"
        + operand + r"\ue002" + operand
        + r"(?![A-Za-z0-9\uE000-\uE01F])",
        same_level_letters,
        text
    )

    # Mixed numerical fractions
    text = re.sub(
        r"(?<![\w.])(\d+)[ \t]*\ue000(\d+)([\ue002\ue003])(\d+)\ue001",
        lambda m: m.group(1) + "\ue00c"
                  + m.group(2) + m.group(3)
                  + m.group(4) + "\ue00d",
        text
    )

    # Superscripts: numbers, negative values and expressions
    def superscript(match):
        base = match.group(1)
        exponent = match.group(2)

        # Remove parentheses around the exponent
        if exponent.startswith("(") and exponent.endswith(")"):
            exponent = exponent[1:-1]

        result = base + "\ue004" + exponent

        if match.end() < len(text) and text[match.end()] not in "\r\n":
            result += "\ue006"

        return result

    # Repeat so expressions such as (X^m)^n are handled
    for _ in range(5):
        updated = re.sub(
            r"(\([^()]*\)|[A-Za-z0-9])\^(\([^()]*\)|-[A-Za-z0-9]+|[A-Za-z0-9]+)",
            superscript,
            text
        )
        if updated == text:
            break
        text = updated

    # Subscripts: H_2O
    def subscript(match):
        value = match.group(2)
        if value.startswith("{"):
            value = value[1:-1]

        base = match.group(1)

        # Numerical right-hand subscripts need no indicator
        if value.isdigit():
            return base + value

        # Letter or expression subscript
        value = "".join(
            chr(0xE100 + ord(c) - ord("a"))
            if "a" <= c <= "z" else c
            for c in value
        )

        result = base + "\ue005" + value

        if match.end() < len(text) and text[match.end()] not in "\r\n":
            result += "\ue006"

        return result

    text = re.sub(
        r"([A-Za-z])_(\{[^{}]+\}|[0-9]+|[A-Za-z])",
        subscript,
        text
    )

    # Recursive radical processing
    def process_radicals(expression, depth=0):
        result = []
        i = 0

        while i < len(expression):
            if expression[i] not in "√∛∜":
                result.append(expression[i])
                i += 1
                continue

            root = expression[i]
            index = {"√": "", "∛": "3", "∜": "4"}[root]
            j = i + 1

            if root == "√":
                indexed = re.match(
                    r"\[(\d+)\]",
                    expression[j:]
                )
                if indexed:
                    index = indexed.group(1)
                    j += indexed.end()

            if j >= len(expression):
                result.append(root)
                i += 1
                continue

            if expression[j] in "({":
                opening = expression[j]
                closing = ")" if opening == "(" else "}"
                level = 1
                k = j + 1

                while k < len(expression) and level:
                    if expression[k] == opening:
                        level += 1
                    elif expression[k] == closing:
                        level -= 1
                    k += 1

                if level:
                    result.append(root)
                    i += 1
                    continue

                body = expression[j + 1:k - 1]
                end_pos = k

            else:
                match = re.match(
                    r"[√∛∜]*(?:[0-9]+(?:\.[0-9]+)?|[A-Za-z])",
                    expression[j:]
                )

                if not match:
                    result.append(root)
                    i += 1
                    continue

                body = match.group()
                end_pos = j + match.end()

            nesting = "\ue009" * depth
            index_part = "\ue008" + index if index else ""

            result.append(
                nesting
                + index_part
                + "\ue007"
                + process_radicals(body, depth + 1)
                + nesting
                + "\ue00b"
            )

            i = end_pos

        return "".join(result)

    text = process_radicals(text)

    # Suppress automatic letter indicators inside radicals
    radical_depth = 0
    fraction_depth = 0
    output = []

    fraction_openings = {
        "\ue000", "\ue00c", "\ue00e", "\ue012"
    }

    fraction_closings = {
        "\ue001", "\ue00d", "\ue00f", "\ue013"
    }

    for char in text:
        if char == "\ue007":
            radical_depth += 1
        elif char == "\ue00b":
            radical_depth = max(0, radical_depth - 1)

        if char in fraction_openings:
            fraction_depth += 1
        elif char in fraction_closings:
            fraction_depth = max(0, fraction_depth - 1)

        if (radical_depth > 0 or fraction_depth > 0) and "a" <= char <= "z":
            char = chr(0xE100 + ord(char) - ord("a"))

        output.append(char)

    text = "".join(output)

    return text


@app.post("/translate-math")
async def translate_math(data: dict):

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():
        return {
            "error": "Please enter a math expression."
        }

    try:
        processed_text = prepare_math_fractions(text)

        result = subprocess.run(
            [
                LOU_TRANSLATE,
                "-f",
                "-d",
                UNICODE_DISPLAY,
                FRACTION_TABLE
            ],
            input=processed_text + "\n",
            text=True,
            capture_output=True,
            timeout=30
        )

        print("MATH INPUT:", repr(text))
        print("PROCESSED MATH:", repr(processed_text))
        print("MATH OUTPUT:", repr(result.stdout))
        print("MATH ERRORS:", repr(result.stderr))
        print("MATH RETURN CODE:", result.returncode)

        if result.returncode != 0:
            return {
                "error": (
                    "Mathematical Braille translation failed. "
                    "Check the backend terminal."
                )
            }

        output = result.stdout.strip()

        if not output:
            return {
                "error": "Mathematical Braille output is empty."
            }

        return {
            "text": output,
            "message": (
                "Math expression translated using the "
                "Indian Braille mathematics test table."
            )
        }

    except Exception as e:
        print("Math translation error:", repr(e))

        return {
            "error": "Could not translate the mathematical expression."
        }


# --------------------------------------------------
# BRF EXPORT
# --------------------------------------------------

@app.post("/format-brf")
async def format_brf(data: dict):

    text = data.get("text", "")

    if not isinstance(text, str) or not text.strip():
        return {
            "error": "Please enter text first."
        }

    try:
        result = subprocess.run(
            [
                LOU_TRANSLATE,
                "-f",
                "en-us-g2.ctb",
            ],
            input=text.rstrip() + "\n",
            text=True,
            capture_output=True,
            timeout=30
        )

        if result.returncode != 0:
            print("BRF export error:", result.stderr)

            return {
                "error": "Braille conversion failed."
            }

        output = result.stdout.rstrip("\r\n")

        if not output.strip():
            return {
                "error": "BRF output is empty."
            }

        return {
            "text": output,
            "message": "Braille export created."
        }

    except Exception as e:
        print("BRF export error:", repr(e))

        return {
            "error": "Could not create Braille export."
        }

