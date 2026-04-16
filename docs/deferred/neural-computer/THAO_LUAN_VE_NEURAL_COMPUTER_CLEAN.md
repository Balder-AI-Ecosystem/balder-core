# Thao luan ve Neural Computer

Tai lieu nay la ban lam sach tu phan thao luan y tuong voi Gemini.

No khong phai test protocol, va cung khong phai implementation plan cho repo JARVIS.

Vai tro cua no la:

- `vision source` cho huong Neural Computer;
- goc tham chieu de doi chieu xem nhung bai test trong `LAB` co dung tinh than y tuong ban dau hay khong;
- nen de dung cung voi:
  - `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
  - `docs/deferred/neural-computer/NEURAL_COMPUTER_STEPWISE_LADDER.md`
  - `docs/deferred/neural-computer/NEURAL_COMPUTER_TURN_EVALUATION_LOG.md`

## Neural Computer la gi

Theo huong thao luan nay, `Neural Computer` khong duoc hieu la mot may tinh co code va module co dinh theo kieu co dien.

No duoc hieu la mot he thong trong do:

- moi truong thuc thi va dieu phoi nam trong mot `latent runtime`;
- tinh toan, bo nho, va giao tiep khong con tach rieng thanh cac khoi nhu `compute / memory / I/O`;
- he thong hoc cach van hanh tu `I/O traces`, thay vi chi chay chuong trinh duoc lap trinh san;
- giao tiep co the dua tren `pixel`, `action`, `state transition`, va cac dau vet quan sat duoc, khong chi dua tren text instructions.

## Khac biet cot loi voi may tinh co dien

### Classical computer

- compute, memory, va I/O la cac thanh phan tach roi;
- logic van hanh dua tren chuong trinh va instruction ro rang;
- phan mem chay tren phan cung hoac runtime da duoc dinh nghia san.

### Neural computer

- `latent runtime`: ban than moi truong chay la trang thai an cua he thong than kinh;
- `neural compute`: tinh toan la bien doi trong khong gian bieu dien;
- `neural memory`: bo nho gan hon voi trang thai hoat dong va dau vet tich luy;
- `neural interfaces`: he thong hoc cach tuong tac voi the gioi qua quan sat va hanh dong.

## Muc tieu dai han cua y tuong

Huong nghi ngoi nay nham toi may doi thay lon:

1. `Khong phu thuoc hoan toan vao lap trinh tuong minh`
- thay vi mo rong bang code thu cong cho tung task, he thong hoc cach tao ra runtime can thiet.

2. `Tu hoc interface primitives`
- vi du tu hoc cach lam viec voi CLI, GUI, browser, hay mot workflow thao tac moi thong qua trace.

3. `Model tro thanh moi truong thuc thi`
- thay vi agent chi la lop dieu khien ben ngoai mot runtime, model tro thanh phan trung tam cua ban than runtime.

## Vi sao y tuong nay quan trong

- no goi y mot huong hop nhat giua world model, memory, planning, va interface learning;
- no mo ra kha nang "huan luyen" mot he thong thay vi chi "lap trinh" no;
- no dat ra cau hoi xem agent systems hien nay co the tien gan hon toi mot he thong tinh toan kieu moi hay khong.

## Cach dung tai lieu nay trong repo JARVIS

Tai lieu nay khong duoc dung de ep JARVIS xay "Neural Computer that" ngay.

No chi nen duoc dung cho 2 viec:

1. `Vision alignment`
- doi chieu xem nhung primitive dang test trong LAB co dung huong voi y tuong goc hay khong.

2. `Spin-out judgment`
- neu ve sau cac primitive va integrated loop tao ra tin hieu ro, thi tai lieu nay giup danh gia xem co dang incubate hoac tach repo rieng khong.

## Dieu quan trong can giu ro

Neu chi dua tren y tuong nay de test, co nguy co truot vao 2 sai lech:

- `over-vision`: noi ve Neural Computer nhu mot he thong da ton tai du xac thuc nghiem chua du;
- `over-pragmatism`: bien toan bo huong Neural Computer thanh vai orchestration tricks, lam mat di tinh than goc cua vision.

Vi vay bo tai lieu dung nen duoc tach thanh 2 lop:

### Lop 1: Vision source

- `docs/deferred/neural-computer/THAO_LUAN_VE_NEURAL_COMPUTER_CLEAN.md`

### Lop 2: Pragmatic evaluation protocol

- `docs/deferred/neural-computer/neural_computer_local_project_v1.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_STEPWISE_LADDER.md`
- `docs/deferred/neural-computer/NEURAL_COMPUTER_TURN_EVALUATION_LOG.md`

## Ket luan

Ban thao luan nay co gia tri nhat khi duoc coi la:

- `nguon y tuong`;
- `khung de doi chieu tinh than`;
- `tai lieu giup danh gia xem huong Neural Computer co dang de dau tu tiep hay khong`.

No khong nen duoc dung mot minh de suy ra:

- implementation plan cua repo JARVIS;
- hay ket luan rang JARVIS da test du y tuong Neural Computer o muc day du.
