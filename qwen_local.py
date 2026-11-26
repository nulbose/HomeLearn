"""Qwen 을 이 컴퓨터 GPU 에 올려 글을 만든다.
core.py(코랩 직접 실행)와 추론 서버가 같이 쓴다. Claude 키나 다른 단계는 불러오지 않는다."""

MODEL_ID = "Qwen/Qwen2.5-7B-Instruct"

SETTINGS = {"model_id": MODEL_ID, "load_in_4bit": True, "quant_type": "nf4",
            "compute_dtype": "float16", "do_sample": False}

_qwen = None

def load():
    """처음 부를 때 한 번만 Qwen 을 4bit 로 GPU 에 올린다."""
    global _qwen
    if _qwen is None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
        quant_config = BitsAndBytesConfig(load_in_4bit=SETTINGS["load_in_4bit"],
                                          bnb_4bit_quant_type=SETTINGS["quant_type"],
                                          bnb_4bit_compute_dtype=getattr(torch, SETTINGS["compute_dtype"]))
        model = AutoModelForCausalLM.from_pretrained(MODEL_ID, quantization_config=quant_config, device_map="auto")

        model.eval()
        _qwen = (tokenizer, model)
    return _qwen


def generate(messages, max_tokens):
    """messages = [{"role": ..., "content": 글}, ...]. 답 글, 입력 토큰 수, 새 토큰 수, 잘렸는지를 돌려준다."""
    import torch
    tokenizer, model = load()
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt, return_tensors="pt").to(model.device)
    with torch.inference_mode():
        outputs = model.generate(**inputs, max_new_tokens=max_tokens, do_sample=SETTINGS["do_sample"],
                                 pad_token_id=tokenizer.eos_token_id)

    n_in = inputs["input_ids"].shape[1]
    new_ids = outputs[0][n_in:]
    text = tokenizer.decode(new_ids, skip_special_tokens=True).strip()
    return text, n_in, len(new_ids), len(new_ids) >= max_tokens

def revision():
    """실제로 내려받은 Qwen 파일의 버전(Hugging Face 커밋). 아직 안 올렸으면 None."""
    return getattr(_qwen[1].config, "_commit_hash", None) if _qwen else None

def gpu():
    """Qwen 이 올라간 GPU 이름. 아직 안 올렸거나 GPU 가 없으면 None."""
    if _qwen is None:
        return None
    import torch
    return torch.cuda.get_device_name(0) if torch.cuda.is_available() else None