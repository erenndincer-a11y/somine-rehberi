# PYTHONPATH bu klasörü gösterdiğinde Python açılışta otomatik yükler: Claude maliyet kaydı + Batch yönlendirmesi.
try:
    import ai_maliyet
    ai_maliyet.kur()
except Exception:
    pass
