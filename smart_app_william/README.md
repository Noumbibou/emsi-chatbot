# smart_app_william

A new Flutter project.

## Backend API

For Flutter Web, the app uses `http://127.0.0.1:8000` by default.

From PowerShell at the repository root, start the backend with:

```powershell
Set-Location D:\Mobile\lab_flutter\backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000
```

For Android or a physical device, override the API address:

```bash
flutter run --dart-define=API_BASE_URL=http://<host-ip>:8000
```

## Getting Started

This project is a starting point for a Flutter application.

A few resources to get you started if this is your first Flutter project:

- [Learn Flutter](https://docs.flutter.dev/get-started/learn-flutter)
- [Write your first Flutter app](https://docs.flutter.dev/get-started/codelab)
- [Flutter learning resources](https://docs.flutter.dev/reference/learning-resources)

For help getting started with Flutter development, view the
[online documentation](https://docs.flutter.dev/), which offers tutorials,
samples, guidance on mobile development, and a full API reference.
