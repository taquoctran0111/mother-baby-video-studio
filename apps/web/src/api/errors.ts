import axios from 'axios'

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 401) return 'Phiên đăng nhập không hợp lệ hoặc đã hết hạn.'
    if (error.response?.status === 403) return 'Bạn không có quyền thực hiện thao tác này.'
    if (error.response?.status === 404) return 'Không tìm thấy kênh hoặc dữ liệu yêu cầu.'
    if (error.response?.status === 409) return 'Dữ liệu bị trùng hoặc đang được sử dụng.'
    if (error.response?.status === 422) return 'Dữ liệu không hợp lệ. Vui lòng kiểm tra biểu mẫu.'
    if (error.response?.status === 429) return 'Quá nhiều lần đăng nhập. Vui lòng thử lại sau.'
    if (error.response?.status === 503) return 'Dịch vụ tạm thời không khả dụng.'
    const data: unknown = error.response?.data
    if (typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string') {
      return data.detail
    }
    return 'Không thể kết nối hoặc xử lý yêu cầu. Vui lòng thử lại.'
  }
  return error instanceof Error ? error.message : 'Đã xảy ra lỗi.'
}
