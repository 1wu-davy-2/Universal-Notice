// 万能通知 Universal Notice · Go 标准库示例（单文件 package main，无需第三方依赖）
//
// 用法：
//   go run sdk/examples/send.go              # 发一条演示验证码通知
//   UNOTIFY_URL=https://notice.example.com UNOTIFY_TOKEN=uns_xxx go run sdk/examples/send.go
//   go build -o unotify-send sdk/examples/send.go && ./unotify-send -title "备份完成" -body "**成功**" -markdown
//
// 环境变量：UNOTIFY_URL、UNOTIFY_TOKEN（也可用 -url / -token 覆盖）。
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

type Action struct {
	Type  string `json:"type"`
	Label string `json:"label"`
	Value string `json:"value"`
}

type NotifyRequest struct {
	Title      string   `json:"title,omitempty"`
	Body       string   `json:"body,omitempty"`
	Format     string   `json:"format,omitempty"`
	Priority   string   `json:"priority,omitempty"`
	Tags       []string `json:"tags,omitempty"`
	Code       string   `json:"code,omitempty"`
	Actions    []Action `json:"actions,omitempty"`
	ClickURL   string   `json:"click_url,omitempty"`
	DedupKey   string   `json:"dedup_key,omitempty"`
	TTLSeconds int      `json:"ttl_seconds,omitempty"`
}

type NotifyResponse struct {
	ID        string `json:"id"`
	Seq       int64  `json:"seq"`
	CreatedAt string `json:"created_at"`
	UpdatedAt string `json:"updated_at"`
	Updated   bool   `json:"updated"`
}

type apiError struct {
	Status  int
	Code    string `json:"code"`
	Message string `json:"message"`
}

func (e *apiError) Error() string {
	return fmt.Sprintf("HTTP %d %s: %s", e.Status, e.Code, e.Message)
}

func envOr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

// Notify 调用 POST /api/v1/notify。
func Notify(baseURL, token string, req NotifyRequest) (*NotifyResponse, error) {
	if baseURL == "" {
		return nil, errors.New("缺少服务地址：请设置 UNOTIFY_URL 或 -url")
	}
	if token == "" {
		return nil, errors.New("缺少来源 Token：请设置 UNOTIFY_TOKEN 或 -token")
	}
	payload, err := json.Marshal(req)
	if err != nil {
		return nil, err
	}
	url := strings.TrimRight(baseURL, "/") + "/api/v1/notify"
	httpReq, err := http.NewRequest(http.MethodPost, url, bytes.NewReader(payload))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("Authorization", "Bearer "+token)
	httpReq.Header.Set("Content-Type", "application/json; charset=utf-8")
	httpReq.Header.Set("Accept", "application/json")
	httpReq.Header.Set("User-Agent", "unotify-go-example/1.0")

	client := &http.Client{Timeout: 15 * time.Second}
	resp, err := client.Do(httpReq)
	if err != nil {
		return nil, fmt.Errorf("无法连接服务器 %s：%w", url, err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))

	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		var body struct {
			Error struct {
				Code    string                 `json:"code"`
				Message string                 `json:"message"`
				Details map[string]interface{} `json:"details"`
			} `json:"error"`
		}
		if json.Unmarshal(raw, &body) == nil && body.Error.Message != "" {
			return nil, &apiError{Status: resp.StatusCode, Code: body.Error.Code, Message: body.Error.Message}
		}
		return nil, &apiError{Status: resp.StatusCode, Code: "http_error", Message: strings.TrimSpace(string(raw))}
	}
	var out NotifyResponse
	if err := json.Unmarshal(raw, &out); err != nil {
		return nil, fmt.Errorf("解析响应失败：%w（原文：%s）", err, string(raw))
	}
	return &out, nil
}

func main() {
	url := flag.String("url", envOr("UNOTIFY_URL", ""), "服务地址，如 https://notice.example.com")
	token := flag.String("token", envOr("UNOTIFY_TOKEN", ""), "来源 Token（uns_ 开头）")
	title := flag.String("title", "GitHub 验证码", "通知标题")
	body := flag.String("body", "您的验证码是 **482913**，10 分钟内有效。", "通知正文")
	code := flag.String("code", "482913", "验证码/密钥（会附带「复制验证码」动作）")
	format := flag.String("format", "markdown", "正文格式：text/markdown/html/code")
	priority := flag.String("priority", "high", "优先级：min/low/default/high/urgent")
	markdown := flag.Bool("markdown", false, "等价于 -format markdown")
	flag.Parse()

	if *markdown {
		*format = "markdown"
	}
	req := NotifyRequest{
		Title:    *title,
		Body:     *body,
		Format:   *format,
		Priority: *priority,
		Code:     *code,
		Tags:     []string{"验证码"},
	}
	if *code != "" {
		req.Actions = []Action{{Type: "copy", Label: "复制验证码", Value: *code}}
		req.TTLSeconds = 600
	}

	res, err := Notify(*url, *token, req)
	if err != nil {
		var ae *apiError
		if errors.As(err, &ae) {
			fmt.Fprintf(os.Stderr, "✗ 服务端返回错误：%v\n", err)
			switch ae.Status {
			case 401:
				fmt.Fprintln(os.Stderr, "  提示：Token 无效或已被轮换，请到控制台「来源」页重新复制。")
			case 403:
				fmt.Fprintln(os.Stderr, "  提示：该来源已被停用。")
			case 429:
				fmt.Fprintln(os.Stderr, "  提示：触发限流，稍后重试。")
			}
		} else {
			fmt.Fprintf(os.Stderr, "✗ %v\n", err)
		}
		os.Exit(1)
	}
	if res.Updated {
		fmt.Printf("✓ 已推送（dedup_key 命中，原地更新） id=%s seq=%d updated_at=%s\n", res.ID, res.Seq, res.UpdatedAt)
	} else {
		fmt.Printf("✓ 已推送 id=%s seq=%d created_at=%s\n", res.ID, res.Seq, res.CreatedAt)
	}
}
