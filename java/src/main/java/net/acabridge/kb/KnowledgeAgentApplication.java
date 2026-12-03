package net.acabridge.kb;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.cloud.openfeign.EnableFeignClients;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * eol-knowledge-agent 启动入口
 *
 * <p>Spring AI Alibaba Graph（Java 版 LangGraph）实现企业内部知识库 Agent。
 * <p>双端同构：Python 端用 langgraph 官方包，Java 端用本应用；状态机设计共享 {@code shared/STATE_MACHINE.md}。
 */
@EnableAsync
@EnableScheduling
@EnableFeignClients(basePackages = "net.acabridge.kb.permission")
@SpringBootApplication(scanBasePackages = {"net.acabridge.kb", "net.acabridge.common"})
public class KnowledgeAgentApplication {

    public static void main(String[] args) {
        SpringApplication.run(KnowledgeAgentApplication.class, args);
    }
}