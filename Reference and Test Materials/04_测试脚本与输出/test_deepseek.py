#!/usr/bin/env python3
"""DeepSeek 连接测试脚本"""
import sys
import requests

def test_deepseek(api_key):
    api_base = "https://api.deepseek.com"
    model_name = "deepseek-chat"

    print(f"测试 DeepSeek API 连接...")
    print(f"API Base: {api_base}")
    print(f"Model: {model_name}")
    print(f"API Key: {api_key[:4]}****{api_key[-4:] if len(api_key) > 8 else ''}")
    print("-" * 50)

    url = f"{api_base}/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 8,
    }

    try:
        r = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=25,
        )

        print(f"Status Code: {r.status_code}")

        if r.status_code == 200:
            data = r.json()
            print(f"✅ 连接成功!")
            print(f"响应: {data.get('choices', [{}])[0].get('message', {}).get('content', '')}")
            return True
        else:
            print(f"❌ 连接失败")
            print(f"响应体: {r.text[:500]}")

            if r.status_code == 401:
                print("\n💡 401 错误说明: API Key 无效或已过期")
            elif r.status_code == 403:
                print("\n💡 403 错误说明: 权限不足，可能是账户余额不足或地区限制")
            elif r.status_code == 429:
                print("\n💡 429 错误说明: 请求频率超限，请稍后重试")
            elif r.status_code == 404:
                print("\n💡 404 错误说明: API 地址不正确")

            return False

    except requests.exceptions.RequestException as e:
        print(f"❌ 网络错误: {e}")

        if "Connection refused" in str(e):
            print("\n💡 可能原因: 网络连接问题、代理配置、或 DNS 解析失败")
        elif "timeout" in str(e).lower():
            print("\n💡 可能原因: 请求超时，检查网络连接或 DeepSeek 服务状态")

        return False

if __name__ == "__main__":
    print("=" * 50)
    print("DeepSeek API 连接测试")
    print("=" * 50)

    api_key = input("请输入 DeepSeek API Key: ").strip()

    if not api_key:
        print("错误: 请提供有效的 API Key")
        sys.exit(1)

    print()
    success = test_deepseek(api_key)

    print()
    if success:
        print("🎉 测试通过!")
    else:
        print("⚠️  测试失败，请检查以上信息")
        print("\n常见问题排查:")
        print("1. API Key 是否正确（从 https://platform.deepseek.com/ 获取）")
        print("2. 账户是否有余额")
        print("3. 网络是否能正常访问 api.deepseek.com")
        print("4. 是否需要配置代理")
