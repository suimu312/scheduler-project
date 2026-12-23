"""Get one fixed model connection for an entire run, including paused jobs."""
import http.client
import json
import os


class LinkError(ValueError):
    pass


def snapshot():
    connection = http.client.HTTPConnection("127.0.0.1", int(os.environ["FLOWPILOT_LINK_PORT"]), timeout=4)
    try:
        connection.request("POST","/internal/model/snapshot",body=b"",
                           headers={"Authorization":"Bearer "+os.environ["FLOWPILOT_LINK_TOKEN"]})
        response = connection.getresponse()
        body = json.loads(response.read())
        if response.status != 200:
            raise ValueError
        return body
    except (ValueError, OSError, http.client.HTTPException) as exc:
        raise LinkError("模型配置暂不可用，请检查系统设置后重试。") from exc
    finally:
        connection.close()


def planning_config():
    info = snapshot()
    return {**{k:info[k] for k in ("model","base_url","timeout_s")},"api_key":info["token"]}


def execution_env(env, live):
    # The process that runs project tasks must never inherit the control token.
    env.pop("FLOWPILOT_LINK_PORT", None)
    env.pop("FLOWPILOT_LINK_TOKEN", None)
    for name in list(env):
        if name.startswith(("LLM_", "ARK_", "OPENAI_", "CODEX_")):
            env.pop(name)
    if live:
        info = snapshot()
        env["FLOWPILOT_PROVIDER"] = info["provider"]
        env["LLM_TIMEOUT_S"] = str(info["timeout_s"])
        for prefix in ("LLM_", "LLM_EXEC_"):
            env[prefix+"MODEL"] = info["model"]
            env[prefix+"API_KEY"] = info["token"]
            env[prefix+"BASE_URL"] = info["base_url"]
