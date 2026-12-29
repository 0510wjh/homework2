"""示例代码：学生成绩与简单计算工具。"""


class Student:
    def __init__(self, name: str, scores: list[float]):
        self.name = name
        self.scores = scores

    def average(self) -> float:
        if not self.scores:
            return 0.0
        return sum(self.scores) / len(self.scores)

    def passed(self, threshold: float = 60.0) -> bool:
        return self.average() >= threshold


def calc_sum(n: int) -> int:
    """计算 1 到 n 的和。"""
    if n <= 0:
        return 0
    return sum(range(1, n + 1))


def grade_of(score: float) -> str:
    """根据分数返回等级。"""
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 60:
        return "C"
    return "D"


if __name__ == "__main__":
    student = Student("小明", [88, 92, 76])
    print("平均分：", student.average())
    print("是否通过：", student.passed())
    print("1~100 的和：", calc_sum(100))
    print("等级：", grade_of(student.average()))
