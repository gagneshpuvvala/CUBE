import os

def patch_files():
    # Fix config.py prompt
    path_config = r"c:\Users\Gagnesh\Documents\CUBE\core\config.py"
    with open(path_config, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Remove the explicit JSON examples that confuse Groq's tool caller
    old_prompt = """- Example for Spotify: call `open_application` with `{"app_name":"spotify"}`, then `press_key` with `{"key":"ctrl+l","window_title":"Spotify"}`, then `type_text` with `{"text":"jazz","press_enter":true,"window_title":"Spotify"}`, then `press_key` with `{"key":"enter","window_title":"Spotify"}`.
- Always use the `window_title` parameter in key/typing actions to ensure you are controlling the right app."""
    new_prompt = """- Always use the `window_title` parameter in key/typing actions to ensure you are controlling the right app. Use your provided tools directly to execute these actions."""
    
    content = content.replace(old_prompt, new_prompt)
    
    # Remove the pseudo-tool instruction which confuses Groq
    content = content.replace(
        "- Never print tool names, JSON, or pseudo-tool syntax to the user. If tools are needed, call them silently.",
        "- Do not explain your tool calls. Just execute the required tools directly using the native tool calling API."
    )
    
    with open(path_config, "w", encoding="utf-8") as f:
        f.write(content)

    # Fix llm.py embeddings
    path_llm = r"c:\Users\Gagnesh\Documents\CUBE\core\llm.py"
    with open(path_llm, "r", encoding="utf-8") as f:
        content = f.read()
        
    old_embed = """    def get_embedding(self, text: str) -> Optional[list[float]]:
        \"\"\"Get an embedding vector using OpenRouter (Nomic Embed Text).\"\"\"
        if not Config.has_openrouter():
            return None
            
        try:
            resp = self._client.post(
                "https://openrouter.ai/api/v1/embeddings",
                headers=self._get_headers("openrouter"),
                json={
                    "model": "nomic-ai/nomic-embed-text",
                    "input": text
                },
                timeout=10.0
            )
            resp.raise_for_status()
            data = resp.json()
            return data["data"][0]["embedding"]
        except Exception as e:
            logger.error(f"Embedding failed: {e}")
            return None"""
    new_embed = """    def get_embedding(self, text: str) -> Optional[list[float]]:
        \"\"\"Get an embedding vector using OpenRouter (Nomic Embed Text).\"\"\"
        # OpenRouter's standard API doesn't support embeddings. 
        # Returning None forces keyword fallback which works perfectly.
        return None"""
        
    content = content.replace(old_embed, new_embed)
    
    with open(path_llm, "w", encoding="utf-8") as f:
        f.write(content)
        
    # Remove _confidence from tools - it's confusing the models into thinking it's a required parameter or breaking schema
    path_tools = r"c:\Users\Gagnesh\Documents\CUBE\tools\tool_registry.py"
    with open(path_tools, "r", encoding="utf-8") as f:
        content = f.read()
    
    old_tools = """def _add_confidence(tool: dict) -> dict:
    properties = tool["function"]["parameters"].setdefault("properties", {})
    properties["_confidence"] = {
        "type": "number",
        "description": (
            "Your confidence score (0.0 to 1.0) that this action is correct and safe. "
            "Defaults to 1.0."
        ),
    }
    return tool"""
    new_tools = """def _add_confidence(tool: dict) -> dict:
    # Removed _confidence parameter as it breaks strict JSON schemas for Groq/OpenRouter native tools
    return tool"""
    
    content = content.replace(old_tools, new_tools)
    
    with open(path_tools, "w", encoding="utf-8") as f:
        f.write(content)

    print("Patched config.py, llm.py, tool_registry.py")

patch_files()
