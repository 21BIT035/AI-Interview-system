import axios from "axios";
export const api = axios.create({ baseURL: "/api", timeout: 20000 });
api.interceptors.request.use((c) => {
  const token = sessionStorage.getItem("session");
  if (token) c.headers.Authorization = "Bearer " + token;
  return c;
});
export const errorText = (e) =>
  e?.response?.data?.error ||
  e?.response?.data?.msg ||
  e?.message ||
  "Request failed";
export const date = (t) => (t ? new Date(t * 1000).toLocaleString() : "—");
export async function download(url, name, params) {
  const { data } = await api.get(url, { params, responseType: "blob" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}
