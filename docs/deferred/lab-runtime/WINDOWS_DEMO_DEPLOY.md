# Windows Demo Deploy

Muc tieu cua tai lieu nay: dua repo len may Windows de show khach nhanh nhat, it rui ro nhat, va dung duong di hien tai cua codebase.

## Muc tieu deploy nhanh nhat

- 1 may Windows duy nhat
- runtime API chay local
- dashboard + chat widget de demo text flow
- tuy chon GUI broker + browser extension neu can demo browser/desktop action

Khong nen mo Internet cong khai o phase show khach dau tien.

## Fast path

Chay launcher demo:

```powershell
.\scripts\start_windows_demo.ps1 -StartGuiBroker
```

Launcher se:

- start GUI broker neu duoc yeu cau
- start runtime supervisor o nen
- doi health endpoint xanh
- in ra dashboard URL, readiness, watchdog

Mac dinh launcher bind `127.0.0.1` de an toan hon cho demo.

Neu bat buoc phai mo trong LAN noi bo:

```powershell
.\scripts\start_windows_demo.ps1 -Public -StartGuiBroker
```

Chi dung `-Public` tren mang tin cay.

## URL can mo

- dashboard: `http://127.0.0.1:8002/dashboard`
- health: `http://127.0.0.1:8002/health`
- watchdog: `http://127.0.0.1:8002/runtime/watchdog`
- product readiness: `http://127.0.0.1:8002/evals/product-readiness/latest`

## Browser/desktop demo

Neu demo browser workflow:

1. giu GUI broker dang chay
2. load unpacked extension tu:
   `browser_extension\coccoc_jarvis_bridge`
3. mo dashboard va chat voi JARVIS

Extension hien tai noi voi runtime API local o port `8002`.

## Nen demo gi de an toan va thuyet phuc

Nen demo:

- dashboard LAB/runtime snapshot
- chat text qua `/dashboard`
- trace/live state
- software interaction da co benchmark pass
- browser observation / click / fill field tren mot flow co kiem soat

Khong nen demo o vong dau:

- public Internet exposure khong auth
- multi-user
- voice Jarvis full duplex
- workflow dai, phuc tap, phu thuoc qua nhieu vao nguon research ben ngoai

## Cach dong goi nhanh nhat cho may demo

Neu may demo la may co dinh:

```powershell
.\scripts\install_runtime_task.ps1 -Mode Login -RunNow
.\scripts\install_gui_broker_task.ps1 -RunNow
```

Cach nay hop voi may Windows dung de trinh dien lap lai nhieu lan.

## Gate toi thieu truoc khi show

1. `/health` tra `200`
2. `/evals/product-readiness/latest` khong duoc `blocked`
3. `/runtime/watchdog` khong duoc co recovery action dang mo
4. neu demo browser/gui, broker phai attach vao interactive desktop session

## Hien trang can nho

- `prod` gate hien tai co the van `degraded` neu watchdog bao stale research sources
- dashboard hien la LAB-first shell, phu hop demo ky thuat hon la consumer app
- voice, auth product, va packaging end-user van chua la duong chinh

Vi vay, duong deploy khon ngoan nhat luc nay la:

- 1 may Windows
- localhost hoac trusted LAN
- dashboard/chat/browser demo co kiem soat
- khong pitch nhu SaaS public-ready
