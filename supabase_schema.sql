-- ============================================================
-- Smart Waste Bin — Task 11: Supabase Account Database Schema
-- Chạy toàn bộ file này trong Supabase Dashboard -> SQL Editor
-- ============================================================

CREATE TABLE IF NOT EXISTS public.users (
    id              BIGSERIAL PRIMARY KEY,
    username        TEXT UNIQUE NOT NULL,
    email           TEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    receive_alerts  BOOLEAN NOT NULL DEFAULT TRUE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Bật Row Level Security để chặn truy cập công khai bằng anon key;
-- Node-RED Backend dùng service_role key sẽ tự động bypass RLS an toàn.
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;

-- ============================================================
-- Seed 2 tài khoản mẫu để demo (mật khẩu đã băm bằng scrypt):
--   1) admin / admin123  (role = 'admin')
--   2) user  / user123   (role = 'user')
-- Đổi lại email thật của bạn sau khi chạy hoặc trên trang Admin!
-- ============================================================
INSERT INTO public.users (username, email, password_hash, role, receive_alerts, is_active)
VALUES
    (
        'admin',
        'admin@example.com',
        '4da0d2fb5049424d8a4a36e25874e74a:b0116426d22fbc5e4c0c2ae84af947a2820f4783e0cda4a7023987043af757045ebd1e16d4d96b641602c0700b3441afe21dc69359e63c8969c8d31edd461f0c',
        'admin',
        TRUE,
        TRUE
    ),
    (
        'user',
        'user@example.com',
        'f9cc82fcfd7fb679427982525ecd7125:9c1841a06c87f42f1f3fa2e99e7e7e3d48bd36181885c0c402ec5b681ca3f49d4798d60277fc82745ae8d229d0e39401d98854785ee7f21459366ba99cfbb1d3',
        'user',
        FALSE,
        TRUE
    )
ON CONFLICT (username) DO NOTHING;
