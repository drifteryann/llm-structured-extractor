"""Fifteen fictional documents in funding-news, datasheet, and report formats."""

from models import Document

FIXTURES = [
    ("Photonic packaging financing",
     "Company: Lumen Accretive Labs\nPhotonics startup raised USD 12.5 million in Series A financing."),
    ("Industrial robotics round",
     "公司：弦穹机器人\n工业机器人企业宣布完成2.8亿元人民币B轮融资。"),
    ("Compliance SaaS seed round",
     "Company: Merrow Compliance Systems\nEnterprise software vendor raised EUR 4.2 million in a seed round."),
    ("Wearable startup financing",
     "公司：雾白穿戴\n消费电子团队完成 3200 万元人民币天使轮融资。"),
    ("Sensor materials financing",
     "Company: Coppervale Sensors\nIndustrial sensor maker announced pre-seed financing. Amount undisclosed."),
    ("Procurement workflow investment",
     "Company: Threadledger Works\nProcurement SaaS company raised GBP 3.6m in Series A+ financing."),
    ("Semiconductor equipment expansion",
     "公司：蓝象光刻\n半导体设备开发商宣布获得战略融资，未披露金额。"),
    ("Edge accelerator datasheet",
     "Company: Quillon Compute\nIndustrial accelerator specifications\n- Clock: １.８ＧＨｚ\n- Peak power: 850 mW\n- Bus: 32 GB/s"),
    ("Wearable battery specification",
     "公司：皓叶手表\n可穿戴产品规格\n• 电池: 0.48 Ah\n• 重量: 0.031 kg\n• 电压: 3900 mV"),
    ("Optical receiver specification",
     "Company: Novaframe Optics\nPhotonics datasheet\nData rate 25Gbps\nTolerance 140 nm\nLatency 240 μs"),
    ("Earbud technical brief",
     "Company: Fernwave Audio\nEarbuds specifications\n• Case battery: 520mAh\n• Energy: 1,950 mWh\n• Total mass: 49 g"),
    ("Industrial sensing module",
     "公司：镜页传感器\n工业传感器技术参数\n温度: −20°C\n频率: 250 kHz\n功耗: 2.5 W"),
    ("Enterprise software industry digest",
     "Industry report on workflow SaaS adoption. Procurement software buyers prioritize audit and integration."),
    ("Consumer devices market snapshot",
     "消费电子行业摘要：智能手机与耳机出货结构变化，产品迭代更强调轻量化。"),
    ("Semiconductor manufacturing digest",
     "Semiconductor industry brief. Two fictitious pilot lines evaluate process tolerance of 0.065 μm and throughput of 10 Gbps."),
]


def mock_documents() -> list[Document]:
    return [
        Document(source_id=f"demo-{i:02d}", title=title, text=text)
        for i, (title, text) in enumerate(FIXTURES, 1)
    ]
