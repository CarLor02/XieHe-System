#!/usr/bin/env python3
"""
手动认证测试工具

用于手动测试已有账号登录
需要后端服务运行在 http://localhost:8000

使用方法:
    python tests/manual/auth_manual.py

@author XieHe Medical System
@created 2025-10-14
"""

import sys

import requests


class Colors:
    """终端颜色"""

    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    END = "\033[0m"
    BOLD = "\033[1m"


class AuthManualTester:
    """认证手动测试器"""

    def __init__(self, base_url: str = "http://localhost:8000"):
        self.base_url = base_url
        self.login_url = f"{base_url}/api/v1/auth/login"

    def print_header(self, title: str):
        """打印标题"""
        print("\n" + "=" * 60)
        print(f"{Colors.BOLD}{title}{Colors.END}")
        print("=" * 60)

    def print_success(self, message: str):
        """打印成功消息"""
        print(f"{Colors.GREEN}✅ {message}{Colors.END}")

    def print_error(self, message: str):
        """打印错误消息"""
        print(f"{Colors.RED}❌ {message}{Colors.END}")

    def print_info(self, message: str):
        """打印信息"""
        print(f"{Colors.BLUE}ℹ️  {message}{Colors.END}")

    def test_login(self, username: str, password: str) -> bool:
        """测试登录"""
        print(f"\n{Colors.YELLOW}测试账号:{Colors.END} {username}")

        try:
            response = requests.post(
                self.login_url,
                json={"username": username, "password": password, "remember_me": False},
                headers={"Content-Type": "application/json"},
                timeout=10,
            )

            print(f"状态码: {response.status_code}")

            if response.status_code == 200:
                data = response.json()["data"]
                self.print_success("登录成功!")

                # 显示用户信息
                user = data.get("user", {})
                if user:
                    print("  用户信息:")
                    print(f"    ID: {user.get('id')}")
                    print(f"    用户名: {user.get('username')}")
                    print(f"    邮箱: {user.get('email')}")
                    print(f"    姓名: {user.get('full_name')}")
                    print(f"    角色: {user.get('roles')}")

                return True
            else:
                self.print_error("登录失败!")
                print(f"  响应: {response.text}")
                return False

        except requests.exceptions.ConnectionError:
            self.print_error("连接失败! 请确保后端服务正在运行")
            return False
        except Exception as e:
            self.print_error(f"请求失败: {e}")
            return False

    def run_all_tests(self):
        """运行所有测试"""
        self.print_header("认证功能手动测试")

        # 测试预定义账号登录
        self.print_header("测试登录功能")

        test_accounts = [
            {"username": "admin", "password": "admin123"},
            {"username": "admin@xiehe.com", "password": "admin123"},
            {"username": "doctor01", "password": "doctor123"},
        ]

        success_count = 0
        for account in test_accounts:
            if self.test_login(account["username"], account["password"]):
                success_count += 1
            print("-" * 60)

        print(f"\n登录测试结果: {success_count}/{len(test_accounts)} 成功")

        # 总结
        self.print_header("测试完成")
        self.print_info("所有手动测试已完成")


def main():
    """主函数"""
    tester = AuthManualTester()

    # 检查命令行参数
    if len(sys.argv) > 1:
        command = sys.argv[1]

        if command == "login":
            # 测试登录
            tester.print_header("测试登录功能")
            tester.test_login("admin", "admin123")

        else:
            print(f"未知命令: {command}")
            print("可用命令: login")
    else:
        # 运行所有测试
        tester.run_all_tests()


if __name__ == "__main__":
    main()
