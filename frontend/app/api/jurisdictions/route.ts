import { proxyBackend } from "@/lib/backend";
export const dynamic = "force-dynamic";
export async function GET(request: Request) {
  return proxyBackend(request, "/api/v1/jurisdictions", "get");
}
