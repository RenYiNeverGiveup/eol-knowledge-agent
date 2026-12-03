package net.acabridge.kb.embedding;

import com.alibaba.fastjson2.JSON;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.RBucket;
import org.redisson.api.RedissonClient;
import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.ai.embedding.EmbeddingResponse;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.List;
import java.util.stream.Collectors;

/**
 * Embedding 服务（含 Redis 缓存）
 *
 * <p>模型：Qwen text-embedding-v3（中文 SOTA），1024 维。
 * <p>缓存策略：文本 MD5 作为 key，TTL 30 天；命中率目标 ≥ 70%。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class EmbeddingService {

    private final EmbeddingModel embeddingModel;
    private final RedissonClient redissonClient;

    private static final String CACHE_KEY_PREFIX = "kb:embedding:";
    private static final Duration CACHE_TTL = Duration.ofDays(30);

    /**
     * 计算单个文本的 Embedding（带缓存）
     */
    public List<Float> embed(String text) {
        if (text == null || text.isBlank()) return List.of();

        String cacheKey = CACHE_KEY_PREFIX + md5(text);
        RBucket<String> bucket = redissonClient.getBucket(cacheKey);

        String cached = bucket.get();
        if (cached != null) {
            return JSON.parseArray(cached, Float.class);
        }

        List<Float> embedding = doEmbed(text);
        bucket.set(JSON.toJSONString(embedding), CACHE_TTL);
        return embedding;
    }

    /**
     * 批量 Embedding（不带缓存，逐条调用 embed）
     */
    public List<List<Float>> embedBatch(List<String> texts) {
        return texts.stream().map(this::embed).collect(Collectors.toList());
    }

    private List<Float> doEmbed(String text) {
        EmbeddingResponse response = embeddingModel.embedForResponse(List.of(text));
        float[] vector = response.getResults().get(0).getOutput();
        List<Float> result = new java.util.ArrayList<>(vector.length);
        for (float v : vector) {
            result.add(v);
        }
        log.debug("[EmbeddingService] 计算完成 dim={}", result.size());
        return result;
    }

    private String md5(String text) {
        try {
            MessageDigest md = MessageDigest.getInstance("MD5");
            byte[] digest = md.digest(text.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(text.hashCode());
        }
    }

    /**
     * 失效缓存（文档更新时调用）
     */
    public void invalidate(String text) {
        redissonClient.getBucket(CACHE_KEY_PREFIX + md5(text)).delete();
    }
}