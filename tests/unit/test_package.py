import re

import bot_pagamentos


def test_package_exposes_semantic_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", bot_pagamentos.__version__)
