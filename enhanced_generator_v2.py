"""
Enhanced PT NGFW Random Rule Generator v2
==========================================
Переработанная версия на основе оригинальных скриптов:
  random_ip.py / random_service.py / random_rules.py / random_complex_rules.py

Новые возможности:
  1. Лимит правил (max_rules)     — не более N правил за запуск
  2. Дублирующие правила          -- точные копии существующих (redundant rules)
  3. Затеняющие правила           -- широкие подсети/ANY-сервис ВЫШЕ специфичных

Порядок запуска (важно!):
  python enhanced_generator_v2.py --mode ip
  python enhanced_generator_v2.py --mode service
  python enhanced_generator_v2.py --mode rules

Или всё сразу:
  python enhanced_generator_v2.py --mode all --max-rules 500

Примеры:
  # 1000 правил, 15% дублей, 10% затеняющих
  python enhanced_generator_v2.py --mode all --max-rules 1000 --dup-ratio 0.15 --shadow-ratio 0.10

  # только правила без дублей и затенения
  python enhanced_generator_v2.py --mode rules --max-rules 300 --no-duplicates --no-shadows

  # только IP-объекты, 200 штук
  python enhanced_generator_v2.py --mode ip --obj-num 200
"""

import requests
import random
import ipaddress
import argparse
from requests.packages.urllib3.exceptions import InsecureRequestWarning
requests.packages.urllib3.disable_warnings(InsecureRequestWarning)

# ─────────────────────────────────────────────────────────────────────────────
# КОНФИГУРАЦИЯ
# ─────────────────────────────────────────────────────────────────────────────

mgmt_ip    = "localhost:3663"
mgmt_login = "semennikovi"
mgmt_pass  = "Wilcome5%"
groupe_name = "generator"
obj_num    = 20          # количество IP-объектов и сервисов при --mode ip/service

# Базовый URL — строится из mgmt_ip один раз, используется везде.
# mgmt_ip может быть "192.168.1.1" или "localhost:3663" — порт не дублируется.
BASE_URL = f"https://{mgmt_ip}/api/v2"

# Параметры генерации правил (переопределяются через CLI)
MAX_RULES      = 500     # жёсткий лимит
DUP_RATIO      = 0.10    # 10% — дублирующие правила
SHADOW_RATIO   = 0.10    # 10% — затеняющие правила

# ─────────────────────────────────────────────────────────────────────────────
# СОСТОЯНИЕ СЕССИИ (глобальное — как в оригинале)
# ─────────────────────────────────────────────────────────────────────────────

global_gr_id = ""
cookies      = ""
headers      = {"Content-Type": "application/json"}

# ─────────────────────────────────────────────────────────────────────────────
# АВТОРИЗАЦИЯ (точно как в оригинале — cookie-сессия)
# ─────────────────────────────────────────────────────────────────────────────

def auth():
    global global_gr_id, cookies

    url     = f"{BASE_URL}/Login"
    payload = {"login": mgmt_login, "password": mgmt_pass}

    response_auth = requests.post(url, json=payload, headers=headers, verify=False)
    if response_auth.status_code == 200:
        print("[+] auth ok")
        cookies = response_auth.cookies

        url = f"{BASE_URL}/GetDeviceGroupsTree"
        r   = requests.post(url, headers=headers, json={}, verify=False, cookies=cookies)
        global_gr_id = get_id_groupe(r.json()["groups"][0])
        print(f"[+] group '{groupe_name}' id={global_gr_id}")
    else:
        print("[-] auth fail")
        exit(1)


def get_id_groupe(groups):
    if groups.get("name") == groupe_name:
        return groups.get("id")
    if "subgroups" in groups:
        for subgroup in groups["subgroups"]:
            result = get_id_groupe(subgroup)
            if result:
                return result
    return None

# ─────────────────────────────────────────────────────────────────────────────
# ШАГ 1 — Создание IP-объектов (random_ip.py логика)
# ─────────────────────────────────────────────────────────────────────────────

def create_ip_objects(count: int):
    """
    Создаёт count объектов с префиксом Source_ и count с префиксом Dest_
    Итого: count * 2 объектов — именно так как в оригинале.
    Диапазон оригинала: 1.0.0.0 – 9.255.255.255
    """
    url = f"{BASE_URL}/CreateNetworkObject"

    ip_start = int(ipaddress.IPv4Address("1.0.0.0"))
    ip_end   = int(ipaddress.IPv4Address("9.255.255.255"))

    for prefix in ["Source", "Dest"]:
        print(f"\n[IP] Создаю {count} объектов {prefix}_*")
        for i in range(count):
            ip  = str(ipaddress.IPv4Address(random.randint(ip_start, ip_end)))
            name = f"{prefix}_{ip.replace('.', '_')}"
            payload = {
                "name":          name,
                "deviceGroupId": global_gr_id,
                "description":   "",
                "value": {"inet": {"inet": f"{ip}/32"}}
            }
            resp = requests.post(url, json=payload, headers=headers, verify=False, cookies=cookies)
            print(f"  [{i+1}/{count}] {name}: {resp.json()}")

# ─────────────────────────────────────────────────────────────────────────────
# ШАГ 2 — Создание сервисов (random_service.py логика)
# ─────────────────────────────────────────────────────────────────────────────

def create_services(count: int):
    """
    Создаёт count сервисов TCP(6) или UDP(17) на случайных портах 1024–65535.
    """
    url = f"{BASE_URL}/CreateService"

    print(f"\n[SVC] Создаю {count} сервисов")
    for i in range(count):
        port  = random.randrange(1024, 65536)
        proto = random.choice(["6", "17"])
        payload = {
            "name":          f"r_{port}",
            "deviceGroupId": global_gr_id,
            "description":   "",
            "protocol":      proto,
            "srcPorts":      [],
            "dstPorts":      [{"singlePort": {"port": port}}]
        }
        resp = requests.post(url, json=payload, headers=headers, verify=False, cookies=cookies)
        print(f"  [{i+1}/{count}] {proto}:{port}: {resp.json()}")

# ─────────────────────────────────────────────────────────────────────────────
# GET-функции (из оригинала random_rules.py + random_complex_rules.py)
# ─────────────────────────────────────────────────────────────────────────────

def get_ip():
    url = f"{BASE_URL}/ListNetworkObjects"
    payload = {
        "deviceGroupId":  global_gr_id,
        "objectKinds":    ["OBJECT_NETWORK_KIND_IPV4_ADDRESS"],
        "offset": 0, "limit": 10000
    }
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code == 200:
        data = resp.json()
        dest_ids = [o["id"] for o in data["addresses"] if o["name"].startswith("Dest")]
        src_ids  = [o["id"] for o in data["addresses"] if o["name"].startswith("Source")]
        print(f"[IP] Загружено: {len(src_ids)} Source, {len(dest_ids)} Dest")
        return dest_ids, src_ids
    else:
        print(f"[-] get_ip error: {resp.status_code} {resp.text}")
        exit(1)


def get_service():
    url = f"{BASE_URL}/ListServices"
    payload = {
        "deviceGroupId":       global_gr_id,
        "objectOriginKinds":   ["OBJECT_ORIGIN_KIND_CUSTOM"],
        "offset": 0, "limit":  10000
    }
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code == 200:
        ids = [o["id"] for o in resp.json()["services"]]
        print(f"[SVC] Загружено: {len(ids)} сервисов")
        return ids
    else:
        print(f"[-] get_service error: {resp.status_code} {resp.text}")
        exit(1)


def get_zones():
    url = f"{BASE_URL}/ListZones"
    resp = requests.post(url, json={"offset": 0, "limit": 10000},
                         headers=headers, cookies=cookies, verify=False)
    if resp.status_code == 200:
        # исключаем Local зоны — как в оригинале
        zones = [z["id"] for z in resp.json()["zones"] if not z["name"].startswith("Local")]
        print(f"[ZONE] Загружено: {len(zones)} зон")
        return zones
    else:
        print(f"[-] get_zones error: {resp.status_code} {resp.text}")
        exit(1)


def get_apps():
    url = f"{BASE_URL}/ListApplications"
    payload = {"deviceGroupId": global_gr_id, "offset": 0, "limit": 10000}
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code == 200:
        ids = [a["id"] for a in resp.json()["applications"]]
        print(f"[APP] Загружено: {len(ids)} приложений")
        return ids
    else:
        print(f"[-] get_apps error: {resp.status_code} {resp.text}")
        return []

# ─────────────────────────────────────────────────────────────────────────────
# Построитель payload правила (точная структура из оригинала)
# ─────────────────────────────────────────────────────────────────────────────

POSSIBLE_ACTIONS = [
    "SECURITY_RULE_ACTION_DROP",
    "SECURITY_RULE_ACTION_ALLOW",
    "SECURITY_RULE_ACTION_DENY",
    "SECURITY_RULE_ACTION_RESET_SERVER",
    "SECURITY_RULE_ACTION_RESET_CLIENT",
    "SECURITY_RULE_ACTION_RESET_BOTH",
]

# Action по умолчанию — если --action не указан, все правила создаются с ALLOW
DEFAULT_ACTION = "SECURITY_RULE_ACTION_ALLOW"

POSSIBLE_LOGS = [
    "SECURITY_RULE_LOG_MODE_NO_LOG",
    "SECURITY_RULE_LOG_MODE_AT_SESSION_START",
    "SECURITY_RULE_LOG_MODE_AT_SESSION_END",
    "SECURITY_RULE_LOG_MODE_AT_RULE_HIT",
    "SECURITY_RULE_LOG_MODE_AT_SESSION_START_AND_END",
]


def build_rule(
    name:        str,
    position:    int,
    src_ids:     list,
    dst_ids:     list,
    svc_ids:     list,
    zone_src:    str,
    zone_dst:    str,
    action:      str  = None,
    log_mode:    str  = None,
    app_ids:     list = None,
    description: str  = "",
) -> dict:
    """
    Собирает payload для CreateSecurityRule.
    Структура точно соответствует оригинальным скриптам.
    app_ids=None → application ANY (как в random_rules.py)
    app_ids=[id] → конкретное приложение (как в random_complex_rules.py)
    """
    return {
        "deviceGroupId": global_gr_id,
        "precedence":    "pre",
        "position":      position,
        "enabled":       True,
        "name":          name,
        "description":   description,
        "sourceZone": {
            "kind":    "RULE_KIND_LIST",
            "objects": {"array": [zone_src]}
        },
        "destinationZone": {
            "kind":    "RULE_KIND_LIST",
            "objects": {"array": [zone_dst]}
        },
        "sourceAddr": {
            "kind":    "RULE_KIND_LIST",
            "objects": {"array": src_ids}
        },
        "destinationAddr": {
            "kind":    "RULE_KIND_LIST",
            "objects": {"array": dst_ids}
        },
        "sourceUser": {
            "kind":    "RULE_USER_KIND_ANY",
            "objects": {}
        },
        "service": {
            "kind":    "RULE_KIND_LIST",
            "objects": {"array": svc_ids}
        },
        "application": (
            {"kind": "RULE_KIND_ANY",  "objects": {}}
            if not app_ids else
            {"kind": "RULE_KIND_LIST", "objects": {"array": app_ids}}
        ),
        "urlCategory": {
            "kind":    "RULE_KIND_ANY",
            "objects": {}
        },
        "action":   action,
        "logMode":  log_mode or random.choice(POSSIBLE_LOGS),
    }


def post_rule(payload: dict) -> dict:
    url  = f"{BASE_URL}/CreateSecurityRule"
    resp = requests.post(url, json=payload, headers=headers, verify=False, cookies=cookies)
    return resp.json()

# ─────────────────────────────────────────────────────────────────────────────
# ШАГ 3 — Генерация правил
# ─────────────────────────────────────────────────────────────────────────────

def create_rules(
    max_rules:    int,
    dup_ratio:    float,
    shadow_ratio: float,
    action:       str  = DEFAULT_ACTION,
    use_apps:     bool = False,
):
    """
    Генерирует правила трёх типов в рамках лимита max_rules.

    ┌─────────────────────────────────────────────────────────┐
    │  Типы правил                                            │
    ├────────────────┬────────────────────────────────────────┤
    │ normal         │ Случайные src/dst/svc — базовый набор  │
    ├────────────────┼────────────────────────────────────────┤
    │ duplicate      │ Точная копия нормального правила        │
    │                │ (те же src/dst/svc/action, новое имя)  │
    │                │ → analyzer_service: redundant rule      │
    ├────────────────┼────────────────────────────────────────┤
    │ shadow         │ Широкая подсеть src+dst, ANY-сервис    │
    │                │ action=ALLOW, вставляется ВЫШЕ (pos=1) │
    │                │ → analyzer_service: shadowed rule       │
    └────────────────┴────────────────────────────────────────┘
    """
    dest_ids, src_ids = get_ip()
    svc_ids           = get_service()
    zones             = get_zones()
    app_ids           = get_apps() if use_apps else []

    # Минимальная проверка
    if len(src_ids) < 5 or len(dest_ids) < 5:
        print("[!] Мало IP-объектов. Запустите сначала --mode ip (минимум 5 Source и 5 Dest)")
        return
    if len(svc_ids) < 5:
        print("[!] Мало сервисов. Запустите сначала --mode service (минимум 5)")
        return
    if not zones:
        print("[!] Нет зон в системе")
        return

    # Распределение бюджета
    n_shadow    = int(max_rules * shadow_ratio)
    n_duplicate = int(max_rules * dup_ratio)
    n_normal    = max_rules - n_shadow - n_duplicate

    print(f"\n{'='*55}")
    print(f"  Генерация правил  (лимит: {max_rules})")
    print(f"  Нормальные:     {n_normal}")
    print(f"  Дублирующие:    {n_duplicate}  ({dup_ratio*100:.0f}%)")
    print(f"  Затеняющие:     {n_shadow}  ({shadow_ratio*100:.0f}%)")
    print(f"{'='*55}")

    created      = 0
    # сохраняем нормальные правила для последующего дублирования
    normal_rules: list[dict] = []

    # ── 3.1 Нормальные правила ────────────────────────────────────────────
    # Логика из random_complex_rules.py: k=5 src, k=5 dst, k=5 services
    print(f"\n[RULES] Нормальные правила ({n_normal})...")
    for i in range(n_normal):
        payload = build_rule(
            name      = f"Random_Rule_{created}",
            position  = created + 1,
            src_ids   = random.sample(src_ids,  k=min(5, len(src_ids))),
            dst_ids   = random.sample(dest_ids, k=min(5, len(dest_ids))),
            svc_ids   = random.sample(svc_ids,  k=min(5, len(svc_ids))),
            zone_src  = random.choice(zones),
            zone_dst  = random.choice(zones),
            action    = action,
            app_ids   = [random.choice(app_ids)] if use_apps and app_ids else None,
            description = "normal",
        )
        result = post_rule(payload)
        created += 1
        normal_rules.append(payload)
        print(f"  [{created}/{max_rules}] normal  {payload['name']}: {result}")

    # ── 3.2 Дублирующие правила ───────────────────────────────────────────
    #
    # ЧТО ТАКОЕ ДУБЛИРУЮЩЕЕ ПРАВИЛО:
    #   Правило A и правило B полностью идентичны по логике:
    #   те же src, dst, service, action.
    #   Если A стоит выше B — B никогда не сработает.
    #   analyzer_service помечает B как "redundant" (избыточное).
    #
    # КАК МЫ ЕГО СОЗДАЁМ:
    #   Берём payload уже созданного нормального правила,
    #   меняем только name и position — всё остальное идентично.
    #
    if n_duplicate > 0 and normal_rules:
        print(f"\n[RULES] Дублирующие правила ({n_duplicate})...")
        for i in range(n_duplicate):
            source  = random.choice(normal_rules)  # берём случайный нормальный

            payload = build_rule(
                name        = f"Duplicate_Rule_{created}",
                position    = created + 1,
                # копируем SRC/DST/SVC/ZONE/ACTION из источника
                src_ids     = source["sourceAddr"]["objects"]["array"],
                dst_ids     = source["destinationAddr"]["objects"]["array"],
                svc_ids     = source["service"]["objects"]["array"],
                zone_src    = source["sourceZone"]["objects"]["array"][0],
                zone_dst    = source["destinationZone"]["objects"]["array"][0],
                action      = source["action"],
                log_mode    = source["logMode"],
                description = f"DUPLICATE of {source['name']}",
            )
            result = post_rule(payload)
            created += 1
            print(f"  [{created}/{max_rules}] dup     {payload['name']} "
                  f"(копия {source['name']}): {result}")

    # ── 3.3 Затеняющие правила ────────────────────────────────────────────
    #
    # ЧТО ТАКОЕ ЗАТЕНЯЮЩЕЕ ПРАВИЛО:
    #   Правило S стоит ВЫШЕ правила A и имеет более широкий критерий:
    #   подсеть /16 покрывает конкретный /32 в правиле A.
    #   Весь трафик, который должен был попасть под A, перехватывается S.
    #   Правило A становится "shadowed" — оно никогда не сработает.
    #
    # КАК МЫ ЕГО СОЗДАЁМ:
    #   1. Создаём IP-объекты типа SUBNET (/8–/24) — широкие диапазоны.
    #   2. Создаём правило с action=ALLOW и этими широкими объектами.
    #   3. Вставляем его на position=1 (самое начало списка).
    #   4. Все более специфичные правила ниже оказываются затенены.
    #
    if n_shadow > 0:
        print(f"\n[RULES] Создаю широкие сетевые объекты для затеняющих правил...")
        shadow_src_pool = _create_subnet_objects("Shadow_Src", min(n_shadow, 20))
        shadow_dst_pool = _create_subnet_objects("Shadow_Dst", min(n_shadow, 20))

        if not shadow_src_pool or not shadow_dst_pool:
            print("[!] Не удалось создать подсетевые объекты — затеняющие правила пропущены")
        else:
            print(f"\n[RULES] Затеняющие правила ({n_shadow})...")
            for i in range(n_shadow):
                # Берём много сервисов чтобы затенить как можно больше правил
                svc_sample = random.sample(svc_ids, k=min(10, len(svc_ids)))

                payload = build_rule(
                    name        = f"Shadow_Rule_{created}",
                    position    = 1,        # ← вставляем В НАЧАЛО
                    src_ids     = [random.choice(shadow_src_pool)],
                    dst_ids     = [random.choice(shadow_dst_pool)],
                    svc_ids     = svc_sample,
                    zone_src    = random.choice(zones),
                    zone_dst    = random.choice(zones),
                    action      = "SECURITY_RULE_ACTION_ALLOW",  # широкий ALLOW
                    log_mode    = "SECURITY_RULE_LOG_MODE_NO_LOG",
                    description = "SHADOW — broad rule, placed at position 1",
                )
                result = post_rule(payload)
                created += 1
                print(f"  [{created}/{max_rules}] shadow  {payload['name']} "
                      f"(pos=1, широкая подсеть): {result}")

    print(f"\n[✓] Создано правил: {created} из {max_rules} запрошенных")


def _create_subnet_objects(prefix: str, count: int) -> list:
    """
    Создаёт IP-объекты типа SUBNET (широкие подсети /8–/24).
    Возвращает список их ID.
    Используется для затеняющих правил.
    """
    url  = f"{BASE_URL}/CreateNetworkObject"
    ids  = []

    for i in range(count):
        # Генерируем случайную подсеть
        prefix_len = random.randint(8, 24)
        base = ipaddress.IPv4Address(random.randint(
            int(ipaddress.IPv4Address("1.0.0.0")),
            int(ipaddress.IPv4Address("9.255.255.255"))
        ))
        net  = ipaddress.IPv4Network(f"{base}/{prefix_len}", strict=False)
        name = f"{prefix}_{str(net.network_address).replace('.', '_')}_{prefix_len}"

        payload = {
            "name":          name,
            "deviceGroupId": global_gr_id,
            "description":   "shadow subnet object",
            "value": {
                "inet": {
                    "inet": f"{net.network_address}/{prefix_len}"
                }
            }
        }
        resp = requests.post(url, json=payload, headers=headers, verify=False, cookies=cookies)
        data = resp.json()
        if "id" in data:
            ids.append(data["id"])
            print(f"  [subnet] {name} ({net.network_address}/{prefix_len}) id={data['id']}")
        else:
            print(f"  [!] Не удалось создать {name}: {data}")

    return ids

# ─────────────────────────────────────────────────────────────────────────────
# ОЧИСТКА — удаление правил, IP-объектов, сервисов из группы устройств
# ─────────────────────────────────────────────────────────────────────────────

def clean_rules():
    """
    Удаляет все правила секции 'pre' в группе устройств.
    Получает список через ListSecurityRules, удаляет каждое через DeleteSecurityRule.
    Удаляются только правила с именами Random_Rule_*, Duplicate_Rule_*, Shadow_Rule_*
    — т.е. только то что создал этот скрипт. Системные правила не трогаются.
    """
    print(f"\n[CLEAN] Получаю список правил в группе '{groupe_name}'...")

    url = f"{BASE_URL}/ListSecurityRules"
    payload = {
        "deviceGroupId": global_gr_id,
        "precedence":    "pre",
        "offset": 0,
        "limit":  10000
    }
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code != 200:
        print(f"  [!] Не удалось получить список правил: {resp.status_code} {resp.text}")
        return

    rules = resp.json().get("rules", [])
    # фильтруем только правила созданные этим скриптом
    our_prefixes = ("Random_Rule_", "Duplicate_Rule_", "Shadow_Rule_")
    to_delete = [r for r in rules if r["name"].startswith(our_prefixes)]

    if not to_delete:
        print("  [i] Правил созданных скриптом не найдено")
        return

    print(f"  Найдено правил для удаления: {len(to_delete)} (всего в группе: {len(rules)})")

    url_del = f"{BASE_URL}/DeleteSecurityRule"
    deleted = 0
    for r in to_delete:
        d = requests.post(url_del,
                          json={"id": r["id"]},
                          headers=headers, cookies=cookies, verify=False)
        if d.status_code == 200:
            deleted += 1
            print(f"  [{deleted}/{len(to_delete)}] удалено правило: {r['name']}  id={r['id']}")
        else:
            print(f"  [!] Ошибка удаления {r['name']}: {d.status_code} {d.text}")

    print(f"[CLEAN] Правил удалено: {deleted}")


def clean_ip_objects():
    """
    Удаляет IP-объекты созданные скриптом (Source_* и Dest_* и Shadow_Src_* Shadow_Dst_*).
    Использует DeleteNetworkObject.
    """
    print(f"\n[CLEAN] Получаю список IP-объектов в группе '{groupe_name}'...")

    url = f"{BASE_URL}/ListNetworkObjects"
    payload = {
        "deviceGroupId": global_gr_id,
        "objectKinds":   ["OBJECT_NETWORK_KIND_IPV4_ADDRESS",
                          "OBJECT_NETWORK_KIND_IPV4_SUBNET"],
        "offset": 0,
        "limit":  10000
    }
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code != 200:
        print(f"  [!] Ошибка: {resp.status_code} {resp.text}")
        return

    objects = resp.json().get("addresses", [])
    our_prefixes = ("Source_", "Dest_", "Shadow_Src_", "Shadow_Dst_")
    to_delete = [o for o in objects if o["name"].startswith(our_prefixes)]

    if not to_delete:
        print("  [i] IP-объектов созданных скриптом не найдено")
        return

    print(f"  Найдено объектов для удаления: {len(to_delete)} (всего в группе: {len(objects)})")

    url_del = f"{BASE_URL}/DeleteNetworkObject"
    deleted = 0
    for o in to_delete:
        d = requests.post(url_del,
                          json={"id": o["id"]},
                          headers=headers, cookies=cookies, verify=False)
        if d.status_code == 200:
            deleted += 1
            print(f"  [{deleted}/{len(to_delete)}] удалён объект: {o['name']}  id={o['id']}")
        else:
            print(f"  [!] Ошибка удаления {o['name']}: {d.status_code} {d.text}")

    print(f"[CLEAN] IP-объектов удалено: {deleted}")


def clean_services():
    """
    Удаляет сервисы созданные скриптом (имя r_<port>).
    Использует DeleteService.
    """
    print(f"\n[CLEAN] Получаю список сервисов в группе '{groupe_name}'...")

    url = f"{BASE_URL}/ListServices"
    payload = {
        "deviceGroupId":     global_gr_id,
        "objectOriginKinds": ["OBJECT_ORIGIN_KIND_CUSTOM"],
        "offset": 0,
        "limit":  10000
    }
    resp = requests.post(url, json=payload, headers=headers, cookies=cookies, verify=False)
    if resp.status_code != 200:
        print(f"  [!] Ошибка: {resp.status_code} {resp.text}")
        return

    services = resp.json().get("services", [])
    # имена созданных сервисов имеют формат r_<port>
    to_delete = [s for s in services if s["name"].startswith("r_")]

    if not to_delete:
        print("  [i] Сервисов созданных скриптом не найдено")
        return

    print(f"  Найдено сервисов для удаления: {len(to_delete)} (всего кастомных: {len(services)})")

    url_del = f"{BASE_URL}/DeleteService"
    deleted = 0
    for s in to_delete:
        d = requests.post(url_del,
                          json={"id": s["id"]},
                          headers=headers, cookies=cookies, verify=False)
        if d.status_code == 200:
            deleted += 1
            print(f"  [{deleted}/{len(to_delete)}] удалён сервис: {s['name']}  id={s['id']}")
        else:
            print(f"  [!] Ошибка удаления {s['name']}: {d.status_code} {d.text}")

    print(f"[CLEAN] Сервисов удалено: {deleted}")


def clean_all():
    """
    Полная очистка группы устройств от всего созданного скриптом.
    Порядок важен: сначала правила (они ссылаются на объекты),
    потом объекты, потом сервисы.
    """
    print(f"\n{'='*55}")
    print(f"  ОЧИСТКА группы устройств '{groupe_name}'")
    print(f"  Будут удалены: правила Random/Duplicate/Shadow,")
    print(f"  IP-объекты Source/Dest/Shadow_Src/Shadow_Dst, сервисы r_*")
    print(f"{'='*55}")

    # подтверждение чтобы случайно не грохнуть продакшн
    confirm = input("\n  Подтвердите очистку (введите 'yes'): ").strip().lower()
    if confirm != "yes":
        print("  [i] Отменено")
        return

    clean_rules()
    clean_ip_objects()
    clean_services()
    print(f"\n[✓] Очистка завершена")


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Enhanced PT NGFW random rule generator v2",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Примеры:
  # Всё сразу, 500 правил, action=ALLOW (по умолчанию)
  python enhanced_generator_v2.py --mode all --max-rules 500

  # 1000 правил, action=DROP, 15% дублей, 10% затеняющих
  python enhanced_generator_v2.py --mode all --max-rules 1000 --action drop --dup-ratio 0.15 --shadow-ratio 0.10

  # Только правила (IP/сервисы уже есть), без спецрежимов
  python enhanced_generator_v2.py --mode rules --max-rules 300 --no-duplicates --no-shadows

  # Только IP-объекты, 200 штук
  python enhanced_generator_v2.py --mode ip --obj-num 200

  # Очистить всё что создал скрипт (правила + объекты + сервисы)
  python enhanced_generator_v2.py --mode clean

  # Удалить только правила
  python enhanced_generator_v2.py --mode clean-rules

  # Удалить только IP-объекты
  python enhanced_generator_v2.py --mode clean-ip

  # Удалить только сервисы
  python enhanced_generator_v2.py --mode clean-services
        """
    )
    p.add_argument("--mode",
                   choices=["ip", "service", "rules", "all",
                             "clean", "clean-rules", "clean-ip", "clean-services"],
                   default="all",
                   help=(
                       "ip=создать IP-объекты; "
                       "service=создать сервисы; "
                       "rules=создать правила; "
                       "all=всё по порядку; "
                       "clean=удалить всё созданное скриптом; "
                       "clean-rules=удалить только правила; "
                       "clean-ip=удалить только IP-объекты; "
                       "clean-services=удалить только сервисы"
                   ))
    p.add_argument("--max-rules",    type=int,   default=MAX_RULES,
                   help=f"Лимит правил (default: {MAX_RULES})")
    p.add_argument("--obj-num",      type=int,   default=obj_num,
                   help=f"Количество IP-объектов/сервисов (default: {obj_num})")
    p.add_argument("--action",
                   choices=["allow", "drop", "deny",
                             "reset_server", "reset_client", "reset_both"],
                   default="allow",
                   help="Action для всех нормальных правил (default: allow). "
                        "Затеняющие правила всегда ALLOW независимо от этого параметра.")
    p.add_argument("--dup-ratio",    type=float, default=DUP_RATIO,
                   help=f"Доля дублирующих правил 0.0–1.0 (default: {DUP_RATIO})")
    p.add_argument("--shadow-ratio", type=float, default=SHADOW_RATIO,
                   help=f"Доля затеняющих правил 0.0–1.0 (default: {SHADOW_RATIO})")
    p.add_argument("--no-duplicates", action="store_true",
                   help="Отключить дублирующие правила")
    p.add_argument("--no-shadows",    action="store_true",
                   help="Отключить затеняющие правила")
    p.add_argument("--use-apps",      action="store_true",
                   help="Добавлять приложения в правила (как random_complex_rules.py)")
    p.add_argument("--force",         action="store_true",
                   help="Пропустить подтверждение при --mode clean")
    return p.parse_args()


def main():
    args = parse_args()

    print("=" * 55)
    print("  PT NGFW Enhanced Generator v2")
    print(f"  MGMT: {mgmt_ip}  |  Device Group: {groupe_name}")
    print("=" * 55)

    auth()

    # ── Режимы очистки ────────────────────────────────────────────────────
    if args.mode == "clean":
        if args.force:
            # --force пропускает интерактивный запрос подтверждения
            clean_rules()
            clean_ip_objects()
            clean_services()
            print("\n[✓] Очистка завершена")
        else:
            clean_all()
        return

    if args.mode == "clean-rules":
        clean_rules()
        print("\n[✓] Готово")
        return

    if args.mode == "clean-ip":
        clean_ip_objects()
        print("\n[✓] Готово")
        return

    if args.mode == "clean-services":
        clean_services()
        print("\n[✓] Готово")
        return

    # ── Режимы генерации ──────────────────────────────────────────────────
    dup_ratio    = 0.0 if args.no_duplicates else args.dup_ratio
    shadow_ratio = 0.0 if args.no_shadows    else args.shadow_ratio

    if dup_ratio + shadow_ratio > 1.0:
        print("[!] --dup-ratio + --shadow-ratio не может превышать 1.0")
        exit(1)

    action_map = {
        "allow":        "SECURITY_RULE_ACTION_ALLOW",
        "drop":         "SECURITY_RULE_ACTION_DROP",
        "deny":         "SECURITY_RULE_ACTION_DENY",
        "reset_server": "SECURITY_RULE_ACTION_RESET_SERVER",
        "reset_client": "SECURITY_RULE_ACTION_RESET_CLIENT",
        "reset_both":   "SECURITY_RULE_ACTION_RESET_BOTH",
    }
    rule_action = action_map[args.action]

    print(f"  action={args.action.upper()}  max_rules={args.max_rules}  "
          f"dup={dup_ratio*100:.0f}%  shadow={shadow_ratio*100:.0f}%")

    if args.mode in ("ip", "all"):
        create_ip_objects(args.obj_num)

    if args.mode in ("service", "all"):
        create_services(args.obj_num)

    if args.mode in ("rules", "all"):
        create_rules(
            max_rules    = args.max_rules,
            dup_ratio    = dup_ratio,
            shadow_ratio = shadow_ratio,
            action       = rule_action,
            use_apps     = args.use_apps,
        )

    print("\n[✓] Готово")


if __name__ == "__main__":
    main()