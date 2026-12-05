# -*- coding: utf-8 -*-
from runner.sanitize import mask_headers, mask_vars


def test_mask_headers_keeps_authorization_plain():
    headers = {
        "authorization": "Bearer eyJ.test.token",
        "Cookie": "sid=abc",
        "X-App": "demo",
    }
    assert mask_headers(headers) == headers


def test_mask_vars_keeps_token_plain():
    vars_dict = {"token": "secret-value", "order_no": "123"}
    assert mask_vars(vars_dict) == vars_dict
