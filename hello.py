class HelloWorld:
    def __init__(self, community) -> None:
        self.count = 0
        self.community = community

    def greet(self):
        self.count += 1
        print(f"Hello World 1 (call {self.count})")

    def goodbye(self):
        self.count += 1
        print(f"Goodbye 2 (call {self.count})")
