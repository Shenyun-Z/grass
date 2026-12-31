# -*- coding: utf-8 -*-
"""v2.0 界面冒烟测试（离屏）

不加载真实模型，只验证：
1. 主窗口能在无显示器环境构建；
2. 分段模型只对更新行发 dataChanged（流式更新不重排全表）；
3. 卡片行高带缓存，同一宽度重复询问不会重复计算；
4. 字号缩放后行高缓存会被清空并重算。
"""
import os

import pytest

pytest.importorskip("PySide6")


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from grass_ui.theme import apply_theme

    apply_theme(app)
    return app


def test_main_window_constructs(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        assert "生草机 v" in window.windowTitle()
        window._raw_text = "第一句。第二句。第三句。"
        window._on_input_change()
        assert window._split_pane.model.total() >= 1
        assert window._input_pane.text() == ""
        assert window._result_pane.text() == ""
    finally:
        window.close()


def test_translate_message_flow(qapp, monkeypatch, tmp_path):
    """模拟引擎消息：某段结果只更新该行，完成后写入历史"""
    import queue

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "第一段。第二段。"
        window._on_input_change()
        window._running = True
        window._msg_queue = queue.Queue()
        window._start_time = 0.0

        window._handle_msg(("step", 0, 0, "中文", "英语", "first step"))
        window._handle_msg(("segment", 0, "英语", "中文", "第一段译文"))
        assert window._seg_results[0] == "第一段译文"
        assert window._split_pane.model.result(0) == "第一段译文"
        assert window._result_pane.text() == "第一段译文"

        window._handle_msg(("done",))
        assert window._running is False
        assert len(window._history) == 1
        assert window._history[0]["result"] == "第一段译文"
    finally:
        window.close()


def test_segment_model_updates_single_row(qapp):
    from PySide6.QtCore import Qt

    from grass_ui.splitview import ROLE_RESULT, SegmentModel

    model = SegmentModel()
    model.set_segments(["甲", "乙", "丙"])
    changed = []
    model.dataChanged.connect(lambda tl, br, roles: changed.append((tl.row(), br.row())))
    model.update_result(1, "译文")
    assert changed == [(1, 1)]
    assert model.data(model.index(1, 0), ROLE_RESULT) == "译文"
    assert model.index(1, 0).data(ROLE_RESULT) == "译文"
    assert model.index(1, 0).data(Qt.DisplayRole) is None


def test_delegate_height_cache(qapp):
    from grass_ui.splitview import CardDelegate, SegmentModel

    model = SegmentModel()
    model.set_segments(["短句", "很长的句子" * 12])
    delegate = CardDelegate()
    index = model.index(1, 0)
    first = delegate.row_height(index, 600)
    assert first > CardDelegate.MIN_H
    # 第二次命中缓存，结果一致
    assert delegate.row_height(index, 600) == first
    # 缓存失效后按新字号重算
    delegate.invalidate()
    assert delegate.row_height(index, 600) >= CardDelegate.MIN_H


def test_zoom_rebuilds_layout(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui import theme
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._set_scale(1.3)
        assert abs(theme.SCALE - 1.3) < 0.01
        window._set_scale(1.0)
        assert abs(theme.SCALE - 1.0) < 0.01
    finally:
        window.close()


def test_langs_and_rounds_stay_in_sync(qapp, monkeypatch, tmp_path):
    """语言列表与轮数必须始终一致，避免链条显示的语言数和列表条数对不上"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._params_pane.set_rounds(2)
        window._on_rounds_change(2)
        assert window._langs_pane.langs() == ["英语", "法语"]
        assert window._params_pane.rounds() == 2

        # 预设/配置带来的语言条数不同时，轮数要跟着语言数走
        window._apply_langs(["英语", "法语", "俄语"])
        assert window._params_pane.rounds() == 3
        assert window._langs_pane.langs() == ["英语", "法语", "俄语"]
        assert window._langs_pane._chain.text() == "中文 → 英语 → 法语 → 俄语 → 中文"

        # 反向兜底：语言列表被直接改动后，刷新链条也会把轮数纠正过来
        window._params_pane.set_rounds(2)
        window._langs_pane.set_langs(["日语", "德语", "俄语"])
        window._update_chain_label()
        assert window._params_pane.rounds() == 3
        assert window._langs_pane._chain.text() == "中文 → 日语 → 德语 → 俄语 → 中文"
    finally:
        window.close()


def test_lang_chips_not_clipped(qapp):
    """多语言方块换行后，滚动区高度要覆盖所有行，不能把后面的语言裁掉"""
    from grass_ui.panes import LangsPane

    pane = LangsPane()
    pane.resize(360, 220)
    pane.show()
    pane.set_langs(["英语", "法语", "俄语", "日语", "德语"])
    for _ in range(5):
        qapp.processEvents()
    host = pane._host
    assert len(pane._buttons) == 5
    bottoms = [b.mapTo(host, b.rect().bottomLeft()).y() for b in pane._buttons]
    # 方块必须全部落在宿主控件高度内（换行后的每一行都可见）
    assert max(bottoms) < host.height()
    pane.close()


def test_row_height_cache_reacts_to_new_segments(qapp):
    """换了一段更长的文字，行高必须重算，不能沿用上一段的单行高度"""
    from grass_ui.splitview import CardDelegate, SegmentModel

    model = SegmentModel()
    delegate = CardDelegate("segment")
    model.set_segments(["短句。"])
    short_h = delegate.row_height(model.index(0, 0), 910)
    long_text = "大华市场怒VR孵化园 拖一次nn热火胡儿，人 人发执偶尔我怕HR 和VR和" * 2
    model.set_segments([long_text])
    long_h = delegate.row_height(model.index(0, 0), 910)
    assert long_h > short_h


def test_strip_space_preview_is_read_only(qapp, monkeypatch, tmp_path):
    """去空格显示的是处理后的预览，只读；切回原文恢复可编辑"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._input_pane.set_text("第一行 有空格\n\n第二行")
        window._on_view_mode("去空格")
        assert window._input_pane._box.isReadOnly()
        window._on_view_mode("原文")
        assert not window._input_pane._box.isReadOnly()
    finally:
        window.close()


def test_stop_keeps_partial_result_in_history(qapp, monkeypatch, tmp_path):
    """停止后队列不再被轮询，已翻译出的部分必须直接落历史"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "第一段。第二段。"
        window._on_input_change()
        window._running = True
        window._start_time = 1.0
        window._seg_results = {0: "第一段译文"}
        window._stop()
        assert window._running is False
        assert len(window._history) == 1
        assert window._history[0]["stopped"] is True
        assert window._history[0]["seg_results"][0] == "第一段译文"
    finally:
        window.close()


def test_start_resets_stop_event(qapp, monkeypatch, tmp_path):
    """再次开始时必须换新的停止事件，否则上一轮被停掉的线程会被复活"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._model_ready = True
        monkeypatch.setattr(window, "_run_translate", lambda *a, **k: None)
        window._raw_text = "一句话。"
        window._on_input_change()
        old = window._STOP_EVENT
        old.set()
        window._start()
        assert window._STOP_EVENT is not old
        assert window._STOP_EVENT.is_set() is False
        window._stop()
    finally:
        window.close()


def test_oversize_text_rejected(qapp, monkeypatch, tmp_path):
    """超过字符上限的读入要被拒绝，避免分段把界面拖死"""
    import grass_ui.mainwindow as mw

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(mw, "MAX_INPUT_CHARS", 10)
    window = mw.MainWindow()
    try:
        text_file = tmp_path / "big.txt"
        text_file.write_text("一二三四五六七八九十十一", encoding="utf-8")
        window._set_input_text_from_file(str(text_file))
        assert window._input_pane.text() == ""
        assert window._raw_text == ""
    finally:
        window.close()


def test_back_translate_all_is_serial(qapp, monkeypatch):
    """一键回译必须串行跑模型，不能同时开 N 个线程抢显存/CPU"""
    import threading
    import time

    import engine
    from grass_ui.dialogs import StepDetailDialog

    state = {"active": 0, "peak": 0}
    lock = threading.Lock()

    def fake_translate(text, src, tgt):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        time.sleep(0.05)
        with lock:
            state["active"] -= 1
        return f"{text}-中文"

    monkeypatch.setattr(engine, "translate_once", fake_translate)
    steps = [("中文", "英语", "hello"), ("英语", "法语", "bonjour"), ("法语", "中文", "salut")]
    dialog = StepDetailDialog(None, 0, steps, "中文")
    try:
        dialog._back_translate_all()
        deadline = time.time() + 5
        while time.time() < deadline and any(
                btn.text() != "已回译" for _, btn in dialog._rows.values()):
            qapp.processEvents()
            time.sleep(0.01)
        assert state["peak"] == 1
        assert all(btn.text() == "已回译" for _, btn in dialog._rows.values())
    finally:
        dialog.close()


def test_append_text_keeps_scroll_when_user_scrolled_up(qapp):
    """用户往上翻看旧结果时，新段追加不能把视图拽回底部"""
    from grass_ui.panes import ResultPane

    pane = ResultPane()
    pane.resize(600, 300)
    pane.show()
    pane.set_text("\n".join(f"第{i}行" for i in range(200)))
    for _ in range(3):
        qapp.processEvents()
    bar = pane._text.verticalScrollBar()
    bar.setValue(0)
    pane.append_text("追加的一段")
    assert bar.value() == 0
    pane.close()


def test_stop_resets_translating_segment(qapp, monkeypatch, tmp_path):
    """停止后不能留下永远停在“翻译中”的段"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "第一段。第二段。"
        window._params_pane.set_threshold(5)
        window._on_input_change()
        window._running = True
        window._msg_queue = __import__("queue").Queue()
        window._handle_msg(("step", 0, 0, "中文", "英语", "x"))
        assert window._seg_states[0] == "translating"
        window._stop()
        assert window._seg_states[0] == "waiting"
        from grass_ui.splitview import ROLE_STATE
        idx = window._split_pane.model.index(0, 0)
        assert window._split_pane.model.data(idx, ROLE_STATE) == "waiting"
    finally:
        window.close()


def test_error_resets_translating_segment(qapp, monkeypatch, tmp_path):
    """出错时同样不能把段卡在“翻译中”"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "第一段。"
        window._params_pane.set_threshold(5)
        window._on_input_change()
        window._running = True
        window._msg_queue = __import__("queue").Queue()
        window._handle_msg(("step", 0, 0, "中文", "英语", "x"))
        window._handle_msg(("error", "模拟失败"))
        assert window._seg_states[0] == "waiting"
        assert window._running is False
    finally:
        window.close()


def test_worker_thread_is_not_daemon(qapp, monkeypatch, tmp_path):
    """翻译线程必须是非 daemon：翻译中关窗时不能把线程强行切断"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        monkeypatch.setattr(window, "_run_translate", lambda *a, **k: None)
        window._raw_text = "一句话。"
        window._on_input_change()
        window._start()
        assert window._worker is not None
        assert window._worker.daemon is False
        window._worker.join(2)
        window._stop()
    finally:
        window.close()


def test_close_event_joins_running_worker(qapp, monkeypatch, tmp_path):
    """关窗时 Worker 还活着，要给它一个有界收尾并落历史"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    class _FakeWorker:
        def __init__(self):
            self.joined = []

        def is_alive(self):
            return True

        def join(self, timeout=None):
            self.joined.append(timeout)

    window = MainWindow()
    try:
        fake = _FakeWorker()
        window._worker = fake
        window._running = True
        window._seg_results = {0: "半截译文"}
        window.close()
        assert fake.joined and fake.joined[0] is not None
        assert window._history and window._history[-1]["stopped"] is True
    finally:
        window.close()


def test_history_dialog_delete_persists_and_refreshes(qapp, monkeypatch, tmp_path):
    """历史弹窗里删除 / 清空后：history.json 要落盘，对照源下拉框要同步刷新"""
    import json

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw
    from grass_ui.dialogs import HistoryDialog

    def sources(window):
        combo = window._result_pane._source
        return [combo.itemText(i) for i in range(combo.count())]

    window = mw.MainWindow()
    hp = tmp_path / "history.json"
    try:
        for text in ("译文一", "译文二"):
            window._raw_text = "第一段。"
            window._on_input_change()
            window._seg_results = {0: text}
            window._result_pane.set_text(text)
            window._add_history_entry()
        assert len(json.loads(hp.read_text("utf-8"))) == 2
        assert len(sources(window)) == 3

        class _DeleteOne(HistoryDialog):
            def exec(self):
                self._delete(self._history[-1])
                self.reject()
                return 0

        monkeypatch.setattr(mw, "HistoryDialog", _DeleteOne)
        window._open_history_dialog()
        assert [r["result"] for r in window._history] == ["译文一"]
        saved = json.loads(hp.read_text("utf-8"))
        assert [r["result"] for r in saved] == ["译文一"]
        assert len(sources(window)) == 2

        class _ClearAll(HistoryDialog):
            def exec(self):
                self._clear()
                self.reject()
                return 0

        monkeypatch.setattr(mw, "HistoryDialog", _ClearAll)
        window._open_history_dialog()
        assert window._history == []
        assert json.loads(hp.read_text("utf-8")) == []
        assert sources(window) == ["原文"]
    finally:
        window.close()


def test_too_many_segments_is_guarded(qapp, monkeypatch, tmp_path):
    """分段数超过上限时不能把几万段塞进预览列表卡死主线程，也不能开始翻译"""
    import grass_ui.mainwindow as mw

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(mw, "MAX_SEGMENTS", 5)
    window = mw.MainWindow()
    try:
        window._model_ready = True
        window._params_pane.set_threshold(5)
        window._raw_text = "一二三四五，" * 6
        window._on_input_change()
        assert window._too_many_segments is True
        assert window._segments == []
        assert window._split_pane.model.total() == 0
        window._start()
        assert window._running is False
        assert "分段过多" in window._control._status.text()

        # 缩短文本后恢复正常分段
        window._raw_text = "一二三。"
        window._on_input_change()
        assert window._too_many_segments is False
        assert window._split_pane.model.total() == 1
    finally:
        window.close()


def test_row_height_cache_not_reused_after_result_update(qapp):
    """更新过译文后重新分段 / 清空结果：版本号不能与缓存撞号，否则沿用旧行高"""
    from grass_ui.splitview import CardDelegate, SegmentModel

    model = SegmentModel()
    delegate = CardDelegate("segment")

    def fresh_height(index):
        return CardDelegate("segment").row_height(index, 910)

    model.set_segments(["甲"])
    short_h = delegate.row_height(model.index(0, 0), 910)
    model.update_result(0, "短")
    assert delegate.row_height(model.index(0, 0), 910) == short_h

    # 上一轮只缓存过很短的行高，换成超长原文后必须重算，否则长段被裁成一行
    model.set_segments(["很长的原文没有任何标点" * 20])
    index = model.index(0, 0)
    assert delegate.row_height(index, 910) == fresh_height(index)
    assert delegate.row_height(index, 910) > short_h

    # 反向：上一条译文很长，重新分段变短后不能沿用旧的大行高
    model.update_result(0, "这是一段很长的译文。" * 20)
    tall = delegate.row_height(index, 910)
    model.set_segments(["短。"])
    index = model.index(0, 0)
    assert tall > fresh_height(index)
    assert delegate.row_height(index, 910) == fresh_height(index)

    # clear_results 同样不能复用带旧译文的行高（原文短、旧译文长才有区分度）
    model.set_segments(["短。"])
    model.update_result(0, "这是一段很长的译文。" * 20)
    index = model.index(0, 0)
    tall_again = delegate.row_height(index, 910)
    model.clear_results()
    index = model.index(0, 0)
    assert delegate.row_height(index, 910) == fresh_height(index)
    assert delegate.row_height(index, 910) < tall_again


def test_compare_source_kept_after_history_refresh(qapp, monkeypatch, tmp_path):
    """新增历史后刷新对照源：内部对照源与下拉框显示必须保持一致"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw

    window = mw.MainWindow()
    try:
        window._raw_text = "第一段。"
        window._on_input_change()
        for text in ("译文一", "译文二"):
            window._seg_results = {0: text}
            window._result_pane.set_text(text)
            window._add_history_entry()
        window._history_compare(window._history[0]["id"])
        label = window._compare_source
        assert window._result_pane.compare_source() == label

        window._seg_results = {0: "译文三"}
        window._result_pane.set_text("译文三")
        window._add_history_entry()
        assert window._compare_source == label
        assert window._result_pane.compare_source() == label
        assert window._result_pane._left_title.text() == label
    finally:
        window.close()


def test_history_delete_then_compare_still_persists(qapp, monkeypatch, tmp_path):
    """弹窗里先删除再点「对照查看」：action 被改写成 compare，删除仍要落盘并刷新对照源"""
    import json

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw
    from grass_ui.dialogs import HistoryDialog

    window = mw.MainWindow()
    hp = tmp_path / "history.json"
    try:
        window._raw_text = "第一段。"
        window._on_input_change()
        for text in ("译文一", "译文二"):
            window._seg_results = {0: text}
            window._result_pane.set_text(text)
            window._add_history_entry()
        deleted_label = window._history_label(window._history[0])

        class _DeleteThenCompare(HistoryDialog):
            def exec(self):
                self._delete(self._history[0])
                self._compare(self._history[-1])
                return 0

        monkeypatch.setattr(mw, "HistoryDialog", _DeleteThenCompare)
        window._open_history_dialog()

        assert [r["result"] for r in window._history] == ["译文二"]
        saved = json.loads(hp.read_text("utf-8"))
        assert [r["result"] for r in saved] == ["译文二"]
        combo = window._result_pane._source
        sources = [combo.itemText(i) for i in range(combo.count())]
        assert deleted_label not in sources
        remaining = window._history_label(window._history[0])
        assert window._compare_source == remaining
        assert window._result_pane.compare_source() == remaining
        assert window._result_view == "对照"
        assert window._result_pane._left_title.text() == remaining
    finally:
        window.close()


def test_file_text_ignored_while_running(qapp, monkeypatch, tmp_path):
    """翻译途中拖入 / 读入文件不能改掉原文，否则历史会把新原文和旧译文拼在一起"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw

    window = mw.MainWindow()
    try:
        window._raw_text = "原文本。"
        window._on_input_change()
        other = tmp_path / "new.txt"
        other.write_text("新文本。", encoding="utf-8")
        window._running = True
        window._set_input_text_from_file(str(other))
        assert window._raw_text == "原文本。"
        assert window._input_pane.text() != "新文本。"

        window._running = False
        window._set_input_text_from_file(str(other))
        assert window._raw_text == "新文本。"
        assert window._input_pane.text() == "新文本。"
    finally:
        window.close()


def test_error_keeps_partial_result_in_history(qapp, monkeypatch, tmp_path):
    """出错时与停止保持一致：出错前已完成的段落要落到历史，不能白跑"""
    import json
    import queue

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "第一段。第二段。"
        window._params_pane.set_threshold(5)
        window._on_input_change()
        window._running = True
        window._msg_queue = queue.Queue()
        window._start_time = 1.0
        window._handle_msg(("step", 0, 0, "中文", "英语", "x"))
        window._handle_msg(("segment", 0, "英语", "中文", "第一段译文"))
        window._handle_msg(("error", "模拟失败"))
        assert window._running is False
        assert "错误" in window._control._status.text()
        assert len(window._history) == 1
        rec = window._history[-1]
        assert rec["stopped"] is True
        assert rec["seg_results"][0] == "第一段译文"
        saved = json.loads((tmp_path / "history.json").read_text("utf-8"))
        assert saved[0]["seg_results"]["0"] == "第一段译文"
    finally:
        window.close()


def test_rounds_change_preserves_custom_langs(qapp, monkeypatch, tmp_path):
    """调整轮数不能把用户改过的语言链整条重置：缩短只截尾，加长在末尾续接"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._langs_pane.set_lang_text(0, "德语")
        window._update_chain_label()
        custom = window._langs_pane.langs()
        assert custom[0] == "德语"

        window._params_pane.set_rounds(12)
        window._on_rounds_change(12)
        assert window._params_pane.rounds() == 12
        assert len(window._langs_pane.langs()) == 12
        assert window._langs_pane.langs()[:len(custom)] == custom
        assert window._langs_pane._chain.text().startswith("中文 → 德语 → ")

        window._params_pane.set_rounds(2)
        window._on_rounds_change(2)
        assert window._langs_pane.langs() == custom[:2]

        # 只有一种自定义语言时加长，续接项不能与最后一项相邻重复
        window._langs_pane.set_langs(["法语"])
        window._update_chain_label()
        window._params_pane.set_rounds(2)
        window._on_rounds_change(2)
        langs = window._langs_pane.langs()
        assert langs[0] == "法语"
        assert len(langs) == 2 and langs[1] != "法语"
        assert "法语 → 法语" not in window._langs_pane._chain.text()
    finally:
        window.close()


def test_result_segments_separated_by_newline(qapp, monkeypatch, tmp_path):
    """多段译文之间用换行分隔，英文等按空格分词的译文不能首尾粘连"""
    import queue

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    from grass_ui.mainwindow import MainWindow

    window = MainWindow()
    try:
        window._raw_text = "甲甲甲甲甲。乙乙乙乙乙。"
        window._params_pane.set_threshold(5)
        window._on_input_change()
        assert len(window._segments) == 2
        window._running = True
        window._msg_queue = queue.Queue()
        window._start_time = 0.0
        window._handle_msg(("segment", 0, "英语", "中文", "Hello"))
        window._handle_msg(("segment", 1, "英语", "中文", "World"))
        assert window._result_pane.text() == "Hello\nWorld"
        window._result_pane.append_text("")
        assert window._result_pane.text() == "Hello\nWorld"
        window._result_pane.clear_text()
        window._result_pane.append_text("新一段")
        assert window._result_pane.text() == "新一段"
    finally:
        window.close()


def test_config_roundtrip_all_params(qapp, monkeypatch, tmp_path):
    """配置文件要完整保存并还原阈值/随机模式/排除语言/译回语言等全部参数"""
    import json

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw

    window = mw.MainWindow()
    try:
        window._apply_langs(["德语", "日语"])
        window._params_pane.set_threshold(35)
        window._params_pane.set_final_lang("英语")
        window._final_lang = "英语"
        window._params_pane.set_random_mode("低强度", emit=True)
        window._excluded_langs = ["英语", "法语"]
        window._update_random_chain_label()
        window._split_puncts = "。；"

        monkeypatch.setattr(
            mw.QInputDialog, "getText",
            staticmethod(lambda *a, **k: ("全参数", True)))
        window._save_config()
        data = json.loads((tmp_path / "configs" / "全参数.json").read_text("utf-8"))
        assert data["threshold"] == 35
        assert data["random_mode"] == "低强度"
        assert data["excluded_langs"] == ["英语", "法语"]
        assert data["split_puncts"] == "。；"
        assert data["final"] == "英语"

        # 打乱当前界面状态后再加载，全部应还原
        window._params_pane.set_random_mode("固定", emit=True)
        window._excluded_langs = []
        window._params_pane.set_threshold(20)
        window._apply_langs(["英语"])
        window._load_config("全参数")
        assert window._params_pane.random_mode() == "低强度"
        assert window._params_pane.threshold() == 35
        assert window._params_pane.final_lang() == "英语"
        assert window._final_lang == "英语"
        assert window._langs == ["德语", "日语"]
        assert window._params_pane.rounds() == 2
        assert window._excluded_langs == ["英语", "法语"]
        assert window._split_puncts == "。；"
        assert window._params_pane.random_mode() == "低强度"
        assert window._params_pane._exclude.isEnabled()
        assert "排除英语+法语" in window._langs_pane._chain.text()
    finally:
        window.close()


def test_config_random_mode_rounds_independent_and_legacy(qapp, monkeypatch, tmp_path):
    """旧版四字段配置仍可加载；随机模式的轮数可以与语言链长度不同"""
    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw

    window = mw.MainWindow()
    try:
        legacy = {"langs": ["英语", "日语"], "final": "中文",
                  "rounds": 2, "split_puncts": "。"}
        assert window._apply_config_data(legacy) is True
        assert window._params_pane.random_mode() == "固定"
        assert window._langs == ["英语", "日语"]

        random_cfg = {"langs": ["英语"], "final": "中文", "rounds": 5,
                      "threshold": 40, "random_mode": "高强度",
                      "excluded_langs": ["英语"]}
        assert window._apply_config_data(random_cfg) is True
        assert window._params_pane.random_mode() == "高强度"
        assert window._params_pane.rounds() == 5
        assert window._langs == ["英语"]
        assert window._excluded_langs == ["英语"]
        assert window._params_pane.threshold() == 40
        assert "随机 × 5 轮" in window._langs_pane._chain.text()

        # 没有任何合法语言的配置必须判为无效而不是静默返回成功
        assert window._apply_config_data({"langs": ["不存在的语言"]}) is False
        assert window._apply_config_data([]) is False
    finally:
        window.close()


def test_config_rejects_reserved_names(qapp, monkeypatch, tmp_path):
    """配置名/导入文件名不能占用配置菜单的保留项，否则会变成看不见的孤儿配置"""
    import json

    monkeypatch.setenv("GRASS_SKIP_MODEL_LOAD", "1")
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    import grass_ui.mainwindow as mw

    window = mw.MainWindow()
    try:
        monkeypatch.setattr(
            mw.QInputDialog, "getText",
            staticmethod(lambda *a, **k: ("配置", True)))
        window._save_config()
        assert not (tmp_path / "configs" / "配置.json").exists()
        assert "保留" in window._toast.text()

        src = tmp_path / "删除配置....json"
        src.write_text(json.dumps({"langs": ["英语"]}, ensure_ascii=False), "utf-8")
        monkeypatch.setattr(
            mw.QFileDialog, "getOpenFileName",
            staticmethod(lambda *a, **k: (str(src), "")))
        window._import_config()
        assert "重名" in window._toast.text()
        assert not (tmp_path / "configs" / "删除配置....json").exists()
    finally:
        window.close()


def test_close_during_model_load_is_bounded(qapp, monkeypatch, tmp_path):
    """模型加载中关窗：定时器要停、加载线程有界等待、不能卡住界面退出"""
    import threading
    import time

    import grass_ui.mainwindow as mw

    started = threading.Event()
    release = threading.Event()

    def slow_get_model():
        started.set()
        release.wait(5)
        return object()

    monkeypatch.delenv("GRASS_SKIP_MODEL_LOAD", raising=False)
    monkeypatch.setenv("GRASS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(mw, "_get_model", slow_get_model)
    window = mw.MainWindow()
    try:
        assert started.wait(2)
        assert window._model_load_thread is not None
        t0 = time.time()
        window.close()
        elapsed = time.time() - t0
        assert elapsed < 2.0
        assert window._closing is True
        timer = window._model_check_timer
        assert timer is None or not timer.isActive()
    finally:
        release.set()
        window.close()
