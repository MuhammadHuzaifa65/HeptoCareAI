# HepatoCare AI — Supabase Integration & Setup Guide

This guide walks you through setting up Supabase PostgreSQL database, Authentication, Row-Level Security (RLS), and Storage buckets for **HepatoCare AI**.

---

## 1. Create a Supabase Project

1. Go to [https://supabase.com](https://supabase.com) and log in or sign up.
2. Click **New Project**.
3. Choose a name (e.g., `hepatocare-ai`), set a secure database password, and select your preferred region.
4. Wait for the project initialization to complete.
   
---

## 2. Run Database Migrations

1. In the Supabase Dashboard, open the **SQL Editor** from the left navigation.
2. Click **New Query**.
3. Open the migration file:
   ```
   supabase/migrations/001_initial_schema.sql
   ```
4. Copy the entire contents of `001_initial_schema.sql` and paste them into the SQL Editor.
5. Click **Run** to execute the migration.

### What the Migration Creates:
- **`profiles` table**: User profiles linked to `auth.users(id)` with auto-updating timestamps.
- **`prediction_records` table**: Encrypted / structured clinical screening results and inputs.
- **`medical_files` table**: Metadata for uploaded medical documents and imaging files.
- **`model_versions` table**: Audit log of machine learning model architectures and versions.
- **Row-Level Security (RLS)**: Enforces that each user can only read, insert, update, or delete their own medical records.
- **`medical-files` Storage Bucket**: Private storage bucket limited to medical file formats (max 50 MB per file) with user-scoped isolation.

---

## 3. Retrieve API Credentials

1. In the Supabase Dashboard, navigate to **Project Settings** (gear icon) -> **API**.
2. Copy the following keys:
   - **Project URL** (e.g. `https://xyzcompany.supabase.co`)
   - **anon / public key** (client-safe key for frontend)
   - **service_role key** (secret key for backend server only — never expose to frontend)

---

## 4. Configure Environment Files

### Frontend Configuration (`frontend/.env`):
```env
VITE_SUPABASE_URL=https://your-project-id.supabase.co
VITE_SUPABASE_ANON_KEY=your-supabase-anon-key-here
VITE_BACKEND_URL=http://localhost:8000
```

### Backend Configuration (`backend/.env`):
```env
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your-supabase-service-role-key-here
SECRET_KEY=your-secure-random-secret-key-at-least-32-chars
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=60
FRONTEND_URL=http://localhost:5173
BACKEND_URL=http://localhost:8000
MAX_UPLOAD_SIZE_MB=50
```

---

## 5. Verify Authentication Settings

1. In Supabase Dashboard, go to **Authentication** -> **URL Configuration**.
2. Under **Site URL**, enter:
   ```
   http://localhost:5173
   ```
3. Under **Redirect URLs**, add:
   ```
   http://localhost:5173/auth/callback
   http://localhost:5173/dashboard
   ```
4. Click **Save**.
