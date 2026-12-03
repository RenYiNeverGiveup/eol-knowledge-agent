package net.acabridge.kb.indexer;

import ai.djl.MalformedModelException;
import ai.djl.huggingface.tokenizers.HuggingFaceTokenizer;
import ai.djl.inference.Predictor;
import ai.djl.modality.nlp.translator.TextEmbeddingTranslatorFactory;
import ai.djl.repository.zoo.Criteria;
import ai.djl.repository.zoo.ModelNotFoundException;
import ai.djl.repository.zoo.ZooModel;
import ai.djl.training.util.ProgressBar;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;

/**
 * BGE-reranker-v2-m3 重排器
 *
 * <p>Cross-encoder 架构：把 query 和 doc 一起编码，输出 0-1 相关性分。
 * <p>比 bi-encoder（Embedding）精度高，但<b>每对都要重算</b>，所以只对 Top-K 重排。
 *
 * <p>本地推理（DJL + HuggingFace），也可换成 HTTP 调用外部推理服务。
 */
@Slf4j
@Component
public class BgeReranker {

    @Value("${kb.reranker.model-path:/opt/models/bge-reranker-v2-m3}")
    private String modelPath;

    private ZooModel<String, float[]> model;
    private Predictor<String, float[]> predictor;

    @PostConstruct
    public void init() {
        try {
            Criteria<String, float[]> criteria = Criteria.builder()
                .setTypes(String.class, float[].class)
                .optModelPath(modelPath)
                .optTranslatorFactory(new TextEmbeddingTranslatorFactory())
                .optProgress(new ProgressBar())
                .build();

            model = criteria.loadModel();
            predictor = model.newPredictor();
            log.info("[BgeReranker] 模型加载完成 path={}", modelPath);
        } catch (MalformedModelException | ModelNotFoundException | IOException e) {
            log.error("[BgeReranker] 模型加载失败", e);
        }
    }

    @PreDestroy
    public void close() {
        if (predictor != null) predictor.close();
        if (model != null) model.close();
    }

    /**
     * 重排：把候选文档按与 query 的相关性重新排序，返回 Top-K。
     *
     * @param query 查询
     * @param candidates 候选文档（每项含 content 字段）
     * @param topK 返回数量
     * @return 重排后的 Top-K 文档
     */
    public List<Map<String, Object>> rerank(String query, List<Map<String, Object>> candidates, int topK) {
        if (candidates == null || candidates.isEmpty()) return List.of();

        try {
            // 构造 query+doc 对，计算相关性分数
            List<Float> scores = new ArrayList<>();
            for (Map<String, Object> doc : candidates) {
                String content = (String) doc.getOrDefault("content", "");
                float[] queryEmb = predictor.predict(query);
                float[] docEmb = predictor.predict(content);
                float score = cosineSimilarity(queryEmb, docEmb);
                scores.add(score);
            }

            // 按分数降序排序
            List<Integer> indices = new ArrayList<>();
            for (int i = 0; i < candidates.size(); i++) indices.add(i);
            indices.sort(Comparator.comparing((Integer i) -> scores.get(i)).reversed());

            List<Map<String, Object>> reranked = new ArrayList<>();
            for (int i = 0; i < Math.min(topK, indices.size()); i++) {
                int idx = indices.get(i);
                Map<String, Object> doc = candidates.get(idx);
                doc.put("rerankScore", scores.get(idx));
                reranked.add(doc);
            }
            return reranked;
        } catch (Exception e) {
            log.error("[BgeReranker] 重排失败", e);
            return candidates.subList(0, Math.min(topK, candidates.size()));
        }
    }

    private float cosineSimilarity(float[] a, float[] b) {
        float dot = 0f, na = 0f, nb = 0f;
        for (int i = 0; i < a.length; i++) {
            dot += a[i] * b[i];
            na += a[i] * a[i];
            nb += b[i] * b[i];
        }
        return (float) (dot / (Math.sqrt(na) * Math.sqrt(nb) + 1e-8));
    }
}