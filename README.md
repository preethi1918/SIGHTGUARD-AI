# 👁️ SIGHTGUARD AI
### One Camera. Multiple Intelligence Systems.

SIGHTGUARD AI is an AI-powered, multi-purpose computer vision platform that transforms a standard laptop webcam into an intelligent monitoring and assistance system.

It combines real-time object detection, human pose estimation, activity recognition, OCR, and AI-powered insights into one unified application.

Instead of building separate systems for different environments, SIGHTGUARD AI provides five selectable intelligence profiles powered by a shared computer vision engine.

---

## 🚀 Key Features

### 1. Smart Workplace & Laboratory Safety
- Personal Protective Equipment (PPE) detection.
- Helmet and safety vest recognition.
- Restricted-zone monitoring.
- Fall-like movement detection.
- Safety incident alerts.

### 2. AI Assistant for Visually Impaired People
- Real-time object recognition.
- Text recognition using OCR.
- AI-powered scene descriptions based on available detections.
- Text-to-speech assistance.
- Voice-based interaction.

### 3. Smart Classroom Intelligence
- Classroom occupancy estimation.
- Hand-raising detection.
- Sitting and standing recognition.
- Classroom activity summaries.
- Privacy-conscious classroom analytics.

### 4. Human Activity Intelligence
- Sitting, standing, walking and running recognition.
- Bending, waving and lying-down activity recognition.
- Human pose estimation.
- Movement duration analysis.
- Unusual activity pattern detection.

### 5. Multi-Purpose Computer Vision
- Shared AI detection engine.
- Configurable detection modules.
- Selectable intelligence profiles.
- Unified event management.
- Real-time monitoring dashboard.

---

## 🧠 How It Works

1. The laptop webcam captures live video.
2. OpenCV processes the camera frames.
3. AI models detect objects and estimate human poses.
4. Activity recognition analyzes movement over time.
5. The selected intelligence profile applies its domain-specific rules.
6. Relevant events are stored in the database.
7. The dashboard displays live results and analytics.
8. The AI assistant answers questions using available application data.

---

## 🏗️ System Architecture

```text
             LAPTOP WEBCAM
                   |
                   v
          OPENCV VIDEO ENGINE
                   |
                   v
       SHARED COMPUTER VISION ENGINE
                   |
          +--------+--------+
          |        |        |
          v        v        v
       Object    Pose      OCR
      Detection Estimation Recognition
          |        |        |
          +--------+--------+
                   |
                   v
         ACTIVITY INTELLIGENCE
                   |
                   v
          PROFILE SELECTION
                   |
     +-------------+-------------+
     |             |             |
     v             v             v
 Workplace     Classroom     Visual
  Safety      Intelligence   Assistance
     |             |             |
     +-------------+-------------+
                   |
                   v
          EVENT INTELLIGENCE
                   |
          +--------+--------+
          |                 |
          v                 v
       DATABASE        AI ASSISTANT
          |                 |
          +--------+--------+
                   |
                   v
           REACT DASHBOARD
```

---

## 🛠️ Technology Stack

| Category | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI Styling | Tailwind CSS |
| Backend | Python, FastAPI |
| Computer Vision | OpenCV |
| Object Detection | YOLO-compatible model |
| Pose Estimation | MediaPipe |
| Object Tracking | ByteTrack or alternative |
| Activity Recognition | GRU / LSTM |
| Anomaly Detection | Isolation Forest |
| OCR | EasyOCR |
| Database | SQLite, SQLAlchemy |
| Real-time Updates | WebSockets |
| Data Visualization | Recharts |

---

## 🔐 Privacy & Security

SIGHTGUARD AI follows a privacy-first approach.

- Local webcam processing by default.
- No continuous video recording.
- No default external webcam image uploads.
- Optional incident snapshots with explicit consent.
- Consent revocation and evidence deletion controls.
- No facial recognition or biometric identification.

---

## 📂 Project Structure

```text
SIGHTGUARD-AI/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   └── profiles/
│   └── package.json
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── vision/
│   │   ├── detection/
│   │   ├── activity/
│   │   ├── profiles/
│   │   ├── chatbot/
│   │   └── database/
│   └── requirements.txt
│
├── tests/
├── docs/
├── .gitignore
└── README.md
```

*The structure above describes the intended organization; update it to match the actual repository.*

---

## ⚙️ Installation & Setup

### Prerequisites
- Python 3.10+
- Node.js 20+
- npm
- Laptop or USB webcam

### 1. Clone the repository

```bash
git clone https://github.com/preethi1918/SIGHTGUARD-AI.git
cd SIGHTGUARD-AI
```

### 2. Start the backend

```bash
cd backend
python -m venv venv
```

Activate the environment:

**Windows**
```bash
venv\Scripts\activate
```

**Linux / macOS**
```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the backend:

```bash
uvicorn app.main:app --reload
```

### 3. Start the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL displayed by Vite in your browser.

*Adjust commands if the actual project entry points differ.*

---

## 📊 Expected Application Capabilities

- Real-time webcam monitoring.
- Five selectable AI profiles.
- Object and pose detection.
- Human activity recognition.
- OCR and voice assistance.
- Event and incident management.
- AI-powered data insights.
- Interactive analytics dashboard.

---

## 🧪 Testing

The project should be validated through:

- Frontend component tests.
- Backend API tests.
- Webcam integration tests.
- AI detection tests.
- Database integration tests.
- Chatbot response-grounding tests.
- Privacy and consent tests.

---

## ⚠️ Limitations

AI predictions are estimates and may produce false detections. Fall-like movement detection does not confirm a medical emergency. Visual assistance should not be treated as a guaranteed navigation or distance-measurement system.

Model availability, performance and licensing depend on the selected implementation.

---

## 🔮 Future Enhancements

- Edge AI optimization.
- Improved temporal activity recognition.
- More configurable safety rules.
- Multilingual voice assistance.
- Advanced event analytics.
- Additional computer vision profiles.
- Improved low-resource device support.

---

## 👩‍💻 Developer

**Preethi Ravi**  
B.Tech – Artificial Intelligence and Data Science

GitHub: [@preethi1918](https://github.com/preethi1918)

---

## ⭐ Support

If you find this project interesting, consider giving the repository a star!

**SIGHTGUARD AI – Making Everyday Environments Smarter Through Computer Vision.**
