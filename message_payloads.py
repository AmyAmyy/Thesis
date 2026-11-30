from ipv8.messaging.payload_dataclass import VariablePayload

class PatchMessage(VariablePayload):
    msg_id = 1
    format_list = ["str", "int"]
    names = ["patch", "clock"]