

class KittManager:
    def __init__(self, config):
        self.config = config
        self.modules = {}
        self.load_modules()