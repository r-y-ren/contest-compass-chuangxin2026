"""_classify_link_lines 单测（R128 叶：ESP/NRF/状态行/噪声判属口径——前缀互斥、FrameError 吞为不定属）。"""
from src.probe_serial_ports._classify_link_lines import _classify_link_lines

ESP_OK = "ESP,1,100,5,2,-52.5"
ESP_OK2 = "ESP,2,200,25,4,-51.0"
NRF_OK = "NRF,1,80,4,1,1"


def test_esp_frame_classifies_esp32():
    assert _classify_link_lines([ESP_OK]) == ("esp32", ESP_OK)


def test_nrf_frame_classifies_nrf24():
    assert _classify_link_lines([NRF_OK]) == ("nrf24", NRF_OK)


def test_status_lines_skipped_until_frame():
    lines = ["[tx] seq=1 fail=0 reconnects=0 rssi=-40", "[reporter] ESB 通道 1", ESP_OK]
    assert _classify_link_lines(lines) == ("esp32", ESP_OK)


def test_status_lines_only_unknown_none():
    assert _classify_link_lines(["[tx] seq=1", "[peer] RF24 begin 失败"]) == ("unknown", None)


def test_empty_input_unknown_none():
    assert _classify_link_lines([]) == ("unknown", None)


def test_bad_checksum_esp_skipped_then_nrf_wins():
    # ESP 坏校验和帧两解析器皆拒（不硬判属）→ 跳过，后续 NRF 帧定属
    assert _classify_link_lines(["ESP,1,100,5,2,-52.5*FF", NRF_OK]) == ("nrf24", NRF_OK)


def test_line_tail_whitespace_tolerated_frame_kept_raw():
    raw = "ESP,3,300,90,9,-49.5\r\n"
    assert _classify_link_lines([raw]) == ("esp32", raw)


def test_non_text_item_swallowed_as_unclassifiable():
    # 非法类型（int）两解析器均 FrameError 拒收 → 吞为不定属，不向上抛
    assert _classify_link_lines([12345, ESP_OK2]) == ("esp32", ESP_OK2)


def test_nrf_bad_field_then_valid_esp():
    assert _classify_link_lines(["NRF,1,abc,4,1,1", ESP_OK]) == ("esp32", ESP_OK)


# ---- B68 修订轮（F2/F3：非 str 项跳过）----


def test_bytes_frame_skipped_not_classified():
    # 签名口径 Iterable[str]：bytes 帧不判属不返回（调用方负责归一）
    assert _classify_link_lines([b"ESP,1,100,5,2,-52.5"]) == ("unknown", None)


def test_evil_str_object_no_escape():
    class Evil:
        def __str__(self):
            raise ValueError("boom-from-str")
    assert _classify_link_lines([Evil(), ESP_OK]) == ("esp32", ESP_OK)
